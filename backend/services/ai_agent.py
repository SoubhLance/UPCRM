"""The AI providers. The copilot (agent/copilot.py) and the win-back drafts use the same ones."""
import asyncio
import logging

import httpx

from config import env

logger = logging.getLogger(__name__)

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
