"""Rules for a draft, in plain Python. An LLM can break its own rules, this code cannot."""
import re
import unicodedata

from agent.drafting import DISCOUNT_PERCENT, PLACEHOLDER
from agent.state import BuyerType

SUBJECT_LENGTH = (5, 80)  # characters
BODY_LENGTH = (80, 1200)

PERCENT = re.compile(r"(\w+(?:[.,]\d+)?)[\s-]*(?:%|percent\b|per cent\b)", re.I)
ALLOWED_PERCENTS = {str(DISCOUNT_PERCENT), "ten"}
OTHER_OFFER = re.compile(
    r"\d+\s*(?:-|\u2013|to)\s*\d+\s*%"  # 10-50%
    r"|[£$€]\s*\d+|\b\d+\s*off\b"
    r"|\bhalf[\s-]*(?:price|off)\b|\bbuy one\b|\bbogo\b"
    r"|\bfree (?:shipping|delivery|postage|gift|item|sample|product)s?\b"
    r"|\b(?:voucher|coupon|cashback|gift card|store credit|(?:promo|discount) code)s?\b",
    re.I,
)
EMAIL = re.compile(r"\S+@\S+")
LINK = re.compile(r"https?:|www\.|\b[a-z0-9-]+\.[a-z]{2,}\b", re.I)
PHONE = re.compile(r"(?:\d[\s().-]*){7,}")
LOYAL_WORDS = re.compile(r"\b(?:loyal|regular)\w*", re.I)


def check_draft(subject: str, body: str, buyer_type: BuyerType) -> list[str]:
    """Return the problems in plain words. An empty list means the draft is fine."""
    problems = []
    # NFKC turns look-alike characters into normal ones, such as a wide percent sign
    text = unicodedata.normalize("NFKC", f"{subject}\n{body}")

    if PLACEHOLDER not in body:
        problems.append(f"{PLACEHOLDER} is missing from the body")
    if re.search(r"[{}\[\]<>]", text.replace(PLACEHOLDER, "")):
        problems.append("there is another placeholder or bracket")

    offers = [m.group() for m in PERCENT.finditer(text) if m.group(1).lower() not in ALLOWED_PERCENTS]
    offers += [m.group() for m in OTHER_OFFER.finditer(text)]
    if offers:
        problems.append(f"offer other than {DISCOUNT_PERCENT}% off: {', '.join(offers)}")

    if EMAIL.search(text):
        problems.append("there is an email address")
    if LINK.search(EMAIL.sub("", text)):
        problems.append("there is a link")
    if PHONE.search(text):
        problems.append("there is a phone number")

    if buyer_type != "regular" and (word := LOYAL_WORDS.search(text)):
        problems.append(f'a {buyer_type} buyer must not be called "{word.group()}"')

    if "\n" in subject or "\r" in subject:
        problems.append("the subject has more than one line")
    for name, value, (low, high) in (("subject", subject, SUBJECT_LENGTH), ("body", body, BODY_LENGTH)):
        if not low <= len(value.strip()) <= high:
            problems.append(f"the {name} has {len(value.strip())} characters, allowed is {low} to {high}")
    return problems
