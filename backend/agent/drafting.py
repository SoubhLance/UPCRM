"""Writes the win-back emails: with the LLM if possible, else from a fixed template."""
import asyncio
import json
import logging

from agent.state import BuyerType, PickedCustomer
from services.ai_agent import call_llm_with_fallback

logger = logging.getLogger(__name__)

DISCOUNT_PERCENT = 10  # the only offer allowed, used by the prompt, the templates and the check
PLACEHOLDER = "{{first_name}}"

TONES: dict[BuyerType, str] = {
    "one_time": "They ordered once. Thank them for giving the shop a try and warmly invite them to a second order. "
    'Do not use the words "loyal", "regular", "VIP" or "valued member".',
    "occasional": "They ordered a few times. Be friendly and say it would be nice to see them again. "
    'Do not use the words "loyal", "regular", "VIP" or "valued member", and do not suggest that they order often.',
    "regular": "They ordered many times. Sound like you know them: thank them for their loyalty and say they are missed.",
}

SYSTEM_PROMPT = f"""You write short win-back emails for an online shop.
You get the buyer type and the number of days since the last order.

Rules:
- Start the body with "Hi {PLACEHOLDER}," exactly like that. Use no other placeholders and no brackets.
- The body must offer {DISCOUNT_PERCENT}% off the next order, with the exact words "{DISCOUNT_PERCENT}% off".
- No other offer: no other discount, money off, gift, points, code or anything free.
- No deadline, date, weekday or pressure, such as "hurry", "limited time" or "do not miss out".
- No links, email addresses, phone numbers or prices.
- Do not invent facts about the shop or the customer. Do not name the buyer type or the exact number of days.
- Subject: under 60 characters. Body: 50 to 100 words, plain text, signed "The shop team".

Reply with JSON only: {{"subject": "...", "body": "..."}}"""

TEMPLATES: dict[BuyerType, dict[str, str]] = {
    "one_time": {
        "subject": "Thank you for your first order",
        "body": f"Hi {PLACEHOLDER},\n\nThank you for giving our shop a try. It has been a while, and we would love "
        f"to welcome you back.\n\nHere is {DISCOUNT_PERCENT}% off your second order.\n\nThe shop team",
    },
    "occasional": {
        "subject": "It would be nice to see you again",
        "body": f"Hi {PLACEHOLDER},\n\nThank you for shopping with us before. It has been a while, and it would be "
        f"nice to see you again.\n\nHere is {DISCOUNT_PERCENT}% off your next order.\n\nThe shop team",
    },
    "regular": {
        "subject": "We miss you",
        "body": f"Hi {PLACEHOLDER},\n\nYou have ordered from us many times, and we are grateful for your loyalty. "
        f"We have missed you.\n\nHere is {DISCOUNT_PERCENT}% off your next order.\n\nThe shop team",
    },
}


def _read_reply(text: str) -> dict:
    """Get subject and body from the reply, also when the LLM adds text around the JSON."""
    # strict=False allows real line breaks inside the JSON text
    reply = json.loads(text[text.find("{"):text.rfind("}") + 1], strict=False)
    subject, body = reply["subject"], reply["body"]
    if not isinstance(subject, str) or not isinstance(body, str):
        raise ValueError("subject and body must be text")
    return {"subject": subject.strip(), "body": body.strip()}


async def _write_one(customer: PickedCustomer, problems: list[str]) -> dict:
    buyer_type = customer["buyer_type"]
    # Only these two facts about the customer leave this computer
    request = json.dumps({"buyer_type": buyer_type, "days_quiet": customer["days_quiet"]})
    if problems:
        request += "\n\nYour last draft was rejected. Write a new one without these problems:\n- "
        request += "\n- ".join(problems)
    try:
        message = await call_llm_with_fallback(
            [{"role": "user", "content": request}],
            system_prompt=f"{SYSTEM_PROMPT}\n\nTone for this buyer: {TONES[buyer_type]}",
        )
        return {**_read_reply(message["content"]), "source": "llm", "provider": message.get("provider", "")}
    except Exception as error:  # no key, no answer or a broken answer: the template always works
        logger.warning("Using the template: %s", type(error).__name__)
        return {**TEMPLATES[buyer_type], "source": "template", "provider": ""}


def write_emails(customers: list[PickedCustomer], problems: dict[int, list[str]]) -> list[dict]:
    """One email per customer, in the same order. The LLM calls run at the same time.

    problems has what check found in the last draft, by customer_id. It is empty the first time.
    """

    async def write_all():
        return await asyncio.gather(*(_write_one(c, problems.get(c["customer_id"], [])) for c in customers))

    return asyncio.run(write_all())
