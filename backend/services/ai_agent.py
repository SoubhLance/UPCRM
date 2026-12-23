import asyncio
import json
import logging

import httpx
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

import services.analytics_service as analytics_service
import services.campaign_service as campaign_service
from config import env
from models import Customer
from services.segmentation_service import INACTIVE_AFTER_DAYS, KNOWN_LABELS, RULE_SEGMENTS, AudienceFilters, apply_filters

logger = logging.getLogger(__name__)

MAX_STEPS = 6
# Model names can be changed in .env. Google shut down gemini-2.5-flash on 1 December 2026
# and routes it to gemini-3.5-flash-lite. Groq shut down llama-3.3-70b-versatile.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
BUSY_STATUSES = (429, 503)  # Gemini is busy or over its limit: wait and try once more
RETRY_WAIT_SECONDS = 2.0


class CopilotNotConfigured(Exception):
    """No API key is set."""


class CopilotUnavailable(Exception):
    """The AI providers did not answer."""


FILTER_PROPERTIES = {
    "days_inactive_min": {"type": "integer", "description": f"More than this many days since the last order. Inactive means {INACTIVE_AFTER_DAYS}"},
    "days_inactive_max": {"type": "integer", "description": "At most this many days since the last order"},
    "segment": {"type": "string", "description": "Segment name: " + "/".join([*RULE_SEGMENTS, *sorted(KNOWN_LABELS)])},
    "channel_preference": {"type": "string", "description": "Filter by channel: whatsapp/sms/email"},
    "min_total_spent": {"type": "number", "description": "Minimum total amount spent"},
    "max_total_spent": {"type": "number", "description": "Maximum total amount spent"},
    "favorite_category": {"type": "string", "description": "Filter by favorite category: Home/Electronics/Books/Clothing"},
    "churn": {"type": "integer", "description": "Churn label in the data: 0 = no, 1 = churned"},
}


def _tool(name: str, description: str, properties: dict, required: list) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


# Tool schemas in standard OpenAI/compatibility format.
# There is no tool that launches a campaign, and there must not be one.
tools = [
    _tool("query_segment", "Get the customer count and average spend for these filters. Returns no individual customers.", FILTER_PROPERTIES, []),
    _tool("preview_segment", "Preview how many customers match the filters, by segment and by channel", FILTER_PROPERTIES, []),
    _tool(
        "create_draft_campaign",
        "Save a DRAFT campaign for the matching customers. Nothing is sent. A person must review and launch it. Give a segment or at least one filter.",
        {
            "campaign_name": {"type": "string", "description": "Name of the campaign"},
            "message_template": {"type": "string", "description": "Message template. Use {name}, {favorite_category}, {days_since_last_order} as placeholders"},
            "channel": {"type": "string", "enum": ["whatsapp", "sms", "email", "auto"], "description": "'auto' uses each customer's preference"},
            **FILTER_PROPERTIES,
        },
        ["campaign_name", "message_template", "channel"],
    ),
    _tool("get_campaign_stats", "Get performance statistics for a campaign", {"campaign_id": {"type": "integer", "description": "Campaign ID to fetch stats for"}}, ["campaign_id"]),
]


def execute_tool(tool_name: str, tool_input: dict, db: Session) -> dict:
    """Run one tool. Bad input from the model becomes an error it can read and fix."""
    try:
        return _run_tool(tool_name, dict(tool_input), db)
    except ValidationError as error:
        fields = ", ".join(str(e["loc"][0]) for e in error.errors() if e["loc"])
        return {"error": f"Wrong or unknown filters: {fields}"}
    except KeyError as error:
        return {"error": f"Missing value: {error.args[0]}"}
    except (ValueError, TypeError) as error:  # also unknown segment and empty audience
        return {"error": str(error)}


def _run_tool(tool_name: str, tool_input: dict, db: Session) -> dict:
    if tool_name == "preview_segment":
        filters = AudienceFilters(**tool_input)

        def count_by(column):
            rows = apply_filters(db, db.query(column, func.count(Customer.customer_id)), filters).group_by(column)
            return {name or "unknown": count for name, count in rows}

        segments = count_by(Customer.segment)
        return {
            "total_customers": sum(segments.values()),
            "segment_breakdown": segments,
            "channel_breakdown": count_by(Customer.channel_preference),
        }

    if tool_name == "query_segment":
        filters = AudienceFilters(**tool_input)
        query = db.query(func.count(Customer.customer_id), func.avg(Customer.total_spent))
        customer_count, avg_spend = apply_filters(db, query, filters).one()
        return {
            "customer_count": customer_count,
            "avg_spend": round(float(avg_spend or 0), 2),
            "segment": filters.segment or "custom filters",
        }

    if tool_name == "create_draft_campaign":
        name = str(tool_input.pop("campaign_name"))[:255]
        message = str(tool_input.pop("message_template"))
        channel = str(tool_input.pop("channel")).lower()
        if channel not in (*campaign_service.CHANNELS, "auto"):
            raise ValueError("channel must be whatsapp, sms, email or auto")
        campaign, audience = campaign_service.create_draft_campaign(
            db, campaign_name=name, channel=channel, message=message, filters=AudienceFilters(**tool_input)
        )
        return {
            "campaign_id": campaign.campaign_id,
            "campaign_name": campaign.campaign_name,
            "status": campaign.status,
            "customers_targeted": audience,
            "max_customers_per_campaign": campaign_service.MAX_AUDIENCE,
            "message": "Draft saved. Nothing was sent. An admin must open the campaign and launch it.",
        }

    if tool_name == "get_campaign_stats":
        campaign_id = int(tool_input["campaign_id"])
        analytics = analytics_service.get_campaign_analytics(db, campaign_id)
        if "error" in analytics:
            return analytics
        return {
            "campaign_id": campaign_id,
            "campaign_name": analytics["campaign_name"],
            "status": analytics["status"],
            "stats": analytics["counts"],
            "delivery_rate": f"{analytics['rates']['delivery_rate']}%",
            "open_rate": f"{analytics['rates']['open_rate']}%",
            "click_rate": f"{analytics['rates']['ctr']}%"
        }

    return {"error": f"Unknown tool: {tool_name}"}


def _providers() -> list[dict]:
    """The providers that have a real key in .env, in the order we try them."""
    providers = [
        {
            "name": "Gemini",
            "key": env("GEMINI_API_KEY"),
            "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "model": env("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
            "timeout": 12.0,  # short, so the fallback starts quickly
            "retries": 1,
        },
        {
            "name": "Groq",
            "key": env("GROQ_API_KEY"),
            "url": "https://api.groq.com/openai/v1/chat/completions",
            "model": env("GROQ_MODEL", DEFAULT_GROQ_MODEL),
            "timeout": 15.0,
            "retries": 0,
        },
    ]
    return [p for p in providers if p["key"] and not p["key"].startswith("your_")]


async def call_llm_with_fallback(messages: list, tools_schema: list = None, system_prompt: str = None) -> dict:
    """
    Executes a chat completion request, trying Gemini first and automatically falling back to Groq
    if Gemini fails, times out, or errors out.
    """
    providers = _providers()
    if not providers:
        raise CopilotNotConfigured("The AI copilot is not set up: add GEMINI_API_KEY or GROQ_API_KEY to backend/.env")

    # Construct unified message list
    formatted_messages = []
    if system_prompt:
        formatted_messages.append({"role": "system", "content": system_prompt})
    for msg in messages:
        keys = ("role", "content", "tool_calls", "tool_call_id", "name")
        formatted_messages.append({k: msg[k] for k in keys if msg.get(k) is not None})

    payload = {
        "messages": formatted_messages,
        "temperature": 0.2
    }
    if tools_schema:
        payload["tools"] = tools_schema
        payload["tool_choice"] = "auto"

    for provider in providers:
        for attempt in range(provider["retries"] + 1):
            try:
                async with httpx.AsyncClient(timeout=provider["timeout"]) as client:
                    response = await client.post(
                        provider["url"],
                        headers={"Authorization": f"Bearer {provider['key']}"},
                        json={**payload, "model": provider["model"]}
                    )
                    response.raise_for_status()
                    message = response.json()["choices"][0]["message"]
                    return {**message, "provider": provider["name"]}
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                logger.warning("%s failed: HTTP %s", provider["name"], status)
                if status in BUSY_STATUSES and attempt < provider["retries"]:
                    await asyncio.sleep(RETRY_WAIT_SECONDS)
                    continue
            except Exception as error:
                logger.warning("%s failed: %s", provider["name"], type(error).__name__)
            break  # any other error: go to the next provider
    raise CopilotUnavailable("The AI service did not answer. Please try again in a moment.")


SYSTEM_PROMPT = f"""You are an AI marketing agent for a CRM system. 
You help marketers reach their customers intelligently.

When a marketer gives you a goal like "re-engage inactive customers":
1. First use preview_segment or query_segment to find matching customers and show the marketer the audience size.
2. Draft a personalized, warm message template using {{name}}, {{favorite_category}}, {{days_since_last_order}} as placeholders.
3. Call create_draft_campaign once to save it as a draft.
4. Give the draft's ID and details, and say that an admin must review and launch it on the Campaigns page.

You cannot launch or send campaigns. Never say that a campaign was launched or sent.
Inactive always means more than {INACTIVE_AFTER_DAYS} days since the last order (segment inactive_customers).
Always be conversational, explain what you're doing at each step.
For inactive customers, use channel='auto' to respect their preferences.
Keep messages friendly, personal and include a clear offer/CTA."""


async def run_agent(user_message: str, db: Session) -> str:
    messages = [{"role": "user", "content": user_message}]
    texts = []

    for _ in range(MAX_STEPS):
        # Call LLM with fallback
        assistant_message = await call_llm_with_fallback(messages, tools_schema=tools, system_prompt=SYSTEM_PROMPT)
        messages.append(assistant_message)
        if assistant_message.get("content"):
            texts.append(assistant_message["content"])

        tool_calls = assistant_message.get("tool_calls")
        if not tool_calls:
            return "\n\n".join(texts)

        # Process requested tool calls
        for tool_call in tool_calls:
            tool_name = tool_call["function"]["name"]
            logger.info("Copilot tool: %s", tool_name)
            try:
                tool_input = json.loads(tool_call["function"]["arguments"] or "{}")
                result = execute_tool(tool_name, tool_input, db)
            except (json.JSONDecodeError, TypeError):
                result = {"error": "The tool arguments are not valid JSON"}

            # Format and append tool result back into history
            messages.append({
                "role": "tool",
                "tool_call_id": tool_call["id"],
                "name": tool_name,
                "content": json.dumps(result)
            })

    texts.append(
        f"I stopped after {MAX_STEPS} steps without finishing. Nothing was sent. "
        "Any draft I made is on the Campaigns page. Please try a simpler request."
    )
    return "\n\n".join(texts)
