"""Writes the win-back emails. The LLM writes only the feeling, the code writes the facts.

The LLM (or a fixed template) gives a subject and a short message. build_body() puts the
message between a fixed greeting, offer line, sign-off and opt-out line, so the facts in
the email never come from the LLM.
"""

import asyncio
import json
import logging

from agent.state import BuyerType, PickedCustomer
from services.ai_agent import call_llm_with_fallback

logger = logging.getLogger(__name__)

DISCOUNT_PERCENT = 10  # the only offer allowed, used by the offer line and the check
PLACEHOLDER = "{{first_name}}"

# The fixed parts of every email
GREETING = f"Hi {PLACEHOLDER},"
# Demo wording: the shop has no real discount system yet. Change it when one exists.
OFFER_LINE = f"Your {DISCOUNT_PERCENT}% off is already on your account and applies to your next order."
SIGN_OFF = "The shop team"
# Demo wording: the real unsubscribe link is added when emails are sent (stage 4).
OPT_OUT_LINE = (
    "If you would rather not get emails like this, you can unsubscribe at any time."
)


def build_body(message: str) -> str:
    return "\n\n".join([GREETING, message.strip(), OFFER_LINE, SIGN_OFF, OPT_OUT_LINE])


TONES: dict[BuyerType, str] = {
    "one_time": "They ordered once. Thank them for trying the shop and say you would be glad to see them again. "
    'Do not use the words "loyal", "regular", "VIP" or "valued member".',
    "occasional": "They ordered a few times. Be friendly and say it would be nice to see them again. "
    'Do not use the words "loyal", "regular", "VIP" or "valued member", and do not suggest that they order often.',
    "regular": "They ordered many times. Thank them for their orders and say they are missed.",
}

SYSTEM_PROMPT = """You write the short personal part of a win-back email for an online shop.
You get the buyer type and the number of days since the last order.
The code adds the greeting, the offer, the sign-off and the unsubscribe line, so you must not.

Write:
- subject: under 60 characters, one line.
- message: 2 or 3 short sentences that say thank you and that they are missed.

Rules for the message:
- No greeting, no sign-off, no names and no placeholders or brackets.
- Do not mention any discount, offer, price, code or how to use one.
- Do not ask them to reply, write or contact the shop.
- Only say what you know. Do not claim how long they have been a customer ("over the years"),
  and do not mention new products, arrivals, collections or stock.
- No deadline, date, weekday or pressure. No links, email addresses or phone numbers.
- Do not name the buyer type or the exact number of days.
- Use a plain, natural tone, like a person who works at the shop.
  Do not use the words "truly", "incredible", "journey" or "community".

Reply with JSON only: {"subject": "...", "message": "..."}"""

TEMPLATES: dict[BuyerType, dict[str, str]] = {
    "one_time": {
        "subject": "Thank you for your first order",
        "message": "Thank you for giving our shop a try. It has been a while, and we would be glad to see you again.",
    },
    "occasional": {
        "subject": "It would be nice to see you again",
        "message": "Thank you for shopping with us before. It has been a while, and it would be nice to see you again.",
    },
    "regular": {
        "subject": "We miss you",
        "message": "Thank you for all your orders, we are grateful for your loyalty. We have missed you and hope "
        "to see you again.",
    },
}


def _read_reply(text: str) -> dict:
    """Get subject and message from the reply, also when the LLM adds text around the JSON."""
    # strict=False allows real line breaks inside the JSON text
    reply = json.loads(text[text.find("{") : text.rfind("}") + 1], strict=False)
    subject, message = reply["subject"], reply["message"]
    if not isinstance(subject, str) or not isinstance(message, str):
        raise ValueError("subject and message must be text")
    return {"subject": subject.strip(), "message": message.strip()}


def make_email(subject: str, message: str) -> dict:
    return {"subject": subject, "message": message, "body": build_body(message)}


async def _write_one(customer: PickedCustomer, problems: list[str]) -> dict:
    buyer_type = customer["buyer_type"]
    # Only these two facts about the customer leave this computer
    request = json.dumps(
        {"buyer_type": buyer_type, "days_quiet": customer["days_quiet"]}
    )
    if problems:
        request += "\n\nYour last draft was rejected. Write a new one without these problems:\n- "
        request += "\n- ".join(problems)
    try:
        reply = await call_llm_with_fallback(
            [{"role": "user", "content": request}],
            system_prompt=f"{SYSTEM_PROMPT}\n\nTone for this buyer: {TONES[buyer_type]}",
        )
        return {
            **make_email(**_read_reply(reply["content"])),
            "source": "llm",
            "provider": reply.get("provider", ""),
        }
    except (
        Exception
    ) as error:  # no key, no answer or a broken answer: the template always works
        logger.warning("Using the template: %s", type(error).__name__)
        return {
            **make_email(**TEMPLATES[buyer_type]),
            "source": "template",
            "provider": "",
        }


def write_emails(
    customers: list[PickedCustomer], problems: dict[int, list[str]]
) -> list[dict]:
    """One email per customer, in the same order. The LLM calls run at the same time.

    problems has what check found in the last draft, by customer_id. It is empty the first time.
    """

    async def write_all():
        return await asyncio.gather(
            *(_write_one(c, problems.get(c["customer_id"], [])) for c in customers)
        )

    return asyncio.run(write_all())
