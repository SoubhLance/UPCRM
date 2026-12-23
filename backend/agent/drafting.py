"""Writes the win-back emails. The LLM writes only the feeling, the code writes the facts.

The LLM (or a fixed template) gives a subject and a short message. build_body() puts the
message between a fixed greeting, offer line, sign-off and opt-out line, so the facts in
the email never come from the LLM. The offer itself is never sent to the LLM.
"""

import asyncio
import json
import logging

from agent.offers import OLD_OFFER, offer_line, valid_line
from agent.state import BuyerType, PickedCustomer, TemplateCopy
from services.ai_agent import call_llm_with_fallback

logger = logging.getLogger(__name__)

GREETING_DAYS = 90  # quiet for this many days or less: a greeting, not a win-back email
PLACEHOLDER = "{{first_name}}"

# The fixed parts of every email
GREETING = f"Hi {PLACEHOLDER},"
SIGN_OFF = "The shop team"
# Demo wording: the real unsubscribe link is added when emails are sent (stage 4).
OPT_OUT_LINE = (
    "If you would rather not get emails like this, you can unsubscribe at any time."
)


def build_body(message: str, offer: dict = OLD_OFFER, valid_until: str | None = None) -> str:
    offer_lines = [offer_line(offer)] + ([valid_line(valid_until)] if valid_until else [])
    return "\n\n".join([GREETING, message.strip(), *offer_lines, SIGN_OFF, OPT_OUT_LINE])


def gets_greeting(days_quiet: int) -> bool:
    """They ordered not long ago, so "we miss you" would be strange."""
    return days_quiet <= GREETING_DAYS


TONES: dict[BuyerType, str] = {
    "one_time": "They ordered once. Thank them for trying the shop and say you would be glad to see them again. "
    'Do not use the words "loyal", "regular", "VIP" or "valued member".',
    "occasional": "They ordered a few times. Be friendly and say it would be nice to see them again. "
    'Do not use the words "loyal", "regular", "VIP" or "valued member", and do not suggest that they order often.',
    "regular": "They ordered many times. Thank them for their orders.",
}

SYSTEM_PROMPT = """You write the short personal part of an email for an online shop.
You get the buyer type and the number of days since the last order. You can also get an occasion and a theme note.
The code adds the greeting, the offer, the sign-off and the unsubscribe line, so you must not.

Write:
- subject: under 60 characters, one line.
- message: 2 or 3 short sentences, see "Kind of email" below.

Rules for the message:
- No greeting line, no sign-off, no names and no placeholders or brackets.
- Do not mention any discount, offer, sale, gift, price, code or how to use one.
- Do not ask them to reply, write or contact the shop.
- Only say what you know. Do not claim how long they have been a customer ("over the years"),
  and do not mention new products, arrivals, collections or stock.
- No deadline, date, weekday or pressure. No links, email addresses or phone numbers.
- The occasion and the theme note only set the mood. You may name the occasion, but not its date.
  Never turn them into an offer, a deadline or a fact about the shop.
- Do not name the buyer type or the exact number of days.
- Use a plain, natural tone, like a person who works at the shop.
  Do not use the words "truly", "incredible", "journey" or "community".

Reply with JSON only: {"subject": "...", "message": "..."}"""

WIN_BACK = "Kind of email: win-back. Say thank you, that it has been a while and that they are missed."
HELLO = (
    "Kind of email: a friendly greeting. They ordered not long ago. Say thank you and wish them well. "
    'Never say or suggest that they were away: no "we miss you", "it has been a while", "come back" or '
    '"welcome back".'
)

# Used when the LLM does not answer or breaks its own rules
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
# The same for customers who get a greeting
HELLO_TEMPLATES: dict[BuyerType, dict[str, str]] = {
    "one_time": {
        "subject": "Thank you for your first order",
        "message": "Thank you for giving our shop a try. We hope you are doing well and would be glad to see you again.",
    },
    "occasional": {
        "subject": "A friendly hello from the shop",
        "message": "Thank you for shopping with us. We hope you are doing well, and it would be nice to see you again.",
    },
    "regular": {
        "subject": "A big thank you from the shop",
        "message": "Thank you for all your orders, we are grateful for your loyalty. We hope you are doing well and "
        "wish you a lovely day.",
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


def make_email(subject: str, message: str, offer: dict = OLD_OFFER, valid_until: str | None = None) -> dict:
    return {"subject": subject, "message": message, "body": build_body(message, offer, valid_until)}


def standard_text(customer: PickedCustomer) -> dict[str, str]:
    """The fixed subject and message for this kind of customer."""
    return (HELLO_TEMPLATES if gets_greeting(customer["days_quiet"]) else TEMPLATES)[customer["buyer_type"]]


async def _write_one(
    customer: PickedCustomer, problems: list[str], template: TemplateCopy | None, again: bool
) -> dict:
    """Only the subject and the message. The offer is not known here, so it cannot reach the LLM."""
    buyer_type, hello = customer["buyer_type"], gets_greeting(customer["days_quiet"])
    # Only these two facts about the customer leave this computer
    facts = {"buyer_type": buyer_type, "days_quiet": customer["days_quiet"]}
    if template:
        facts |= {"occasion": template["occasion"], "theme_note": template["theme_note"]}
    request = json.dumps(facts, ensure_ascii=False)
    if problems:
        request += "\n\nYour last draft was rejected. Write a new one without these problems:\n- "
        request += "\n- ".join(problems)
    elif again:
        request += "\n\nWrite it in a different way than last time."
    try:
        reply = await call_llm_with_fallback(
            [{"role": "user", "content": request}],
            system_prompt=f"{SYSTEM_PROMPT}\n\n{HELLO if hello else WIN_BACK}\nTone for this buyer: {TONES[buyer_type]}",
        )
        return {
            **_read_reply(reply["content"]),
            "source": "llm",
            "provider": reply.get("provider", ""),
        }
    except (
        Exception
    ) as error:  # no key, no answer or a broken answer: the template always works
        logger.warning("Using the template: %s", type(error).__name__)
        return {
            **standard_text(customer),
            "source": "template",
            "provider": "",
        }


def write_emails(
    customers: list[PickedCustomer], problems: dict[int, list[str]], templates: list[TemplateCopy | None],
    again: bool = False,
) -> list[dict]:
    """One subject and message per customer, in the same order. The LLM calls run at the same time.

    problems has what check found in the last draft, by customer_id. It is empty the first time.
    templates has one for each customer. again: a person did not want the last text.
    """

    async def write_all():
        return await asyncio.gather(
            *(_write_one(c, problems.get(c["customer_id"], []), template, again)
              for c, template in zip(customers, templates))
        )

    return asyncio.run(write_all())
