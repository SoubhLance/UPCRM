"""Rules for a draft, in plain Python. An LLM can break its own rules, this code cannot.

The rules are strict on purpose: a wrong rejection costs one redraft, a wrong pass could reach a customer.
The problem texts go back to the LLM for the redraft, so they must not contain customer details.
"""
import re
import unicodedata

from agent.drafting import DISCOUNT_PERCENT, PLACEHOLDER
from agent.state import BuyerType

SUBJECT_LENGTH = (5, 80)  # characters
BODY_LENGTH = (80, 1200)


def _words(*patterns: str) -> re.Pattern:
    return re.compile("|".join(patterns), re.I)


NUMBER = (
    r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen"
    r"|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred)"
)
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"

OUR_OFFER = _words(rf"(?<![\d.,]){DISCOUNT_PERCENT}\s?% off\b")
PERCENT = _words(r"(\w+(?:[.,]\d+)?)[\s-]*(?:%|percent\b|per cent\b)")
ALLOWED_PERCENTS = {str(DISCOUNT_PERCENT), "ten"}
OTHER_OFFER = _words(
    r"\d+\s*(?:-|\u2013|to)\s*\d+\s*%",  # 10-50%
    r"[£$€]\s*\d+", r"\d+\s*[£$€]", r"\b\d+\s*off\b", rf"\b{NUMBER} off\b",
    r"\b(?:pounds?|quid|dollars?|euros?|pence|cents|gbp|usd|eur)\b",
    r"\bhalf[\s-]*(?:price|off)\b", r"\bbuy one\b", r"\bbogo\b",
    r"(?<!feel )(?<!-)\bfree\b", r"\bfreebies?\b", r"\bgifts?\b", r"\bcomplimentary\b", r"\bon the house\b",
    r"\bpoints\b", r"\bbonus(?:es)?\b", r"\brewards?\b",
    r"\b(?:vouchers?|coupons?|cashback|store credit|(?:promo|discount) codes?)\b",
)
PRESSURE = _words(
    r"\b(?:only|valid|available) until\b", r"\buntil (?:the end|midnight)\b", r"\bends? (?:in|on|soon|today)\b",
    r"\bexpir(?:es?|ed|ing|y)\b", r"\bhurry\b", r"\b(?:last|final) chance\b", r"\b(?:limited|short)[\s-]time\b",
    r"\bact (?:now|fast)\b", r"\bmiss out\b", r"\btoo late\b", r"\brunning out\b", r"\bdeadline\b",
    r"\b(?:stocks?|supplies) lasts?\b", r"\b(?:today only|only today|tonight|tomorrow|midnight)\b",
    r"\b(?:within|in|for|next) (?:the )?(?:next )?\d+ (?:hours?|days?|weeks?)\b",
    r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b",
    rf"\b\d{{1,2}}(?:st|nd|rd|th)? (?:of )?{MONTH}\b", rf"\b{MONTH} \d{{1,2}}(?:st|nd|rd|th)?\b",
    # Month names alone, without "may" and "march", which are also normal words
    r"\b(?:january|february|april|june|july|august|september|october|november|december)\b",
    r"\b(?!24/7\b)\d{1,4}[/.-]\d{1,2}(?:[/.-]\d{1,4})?\b(?!\s*%)",
    r"\b(?:by|on|before|until) the \d{1,2}(?:st|nd|rd|th)\b",
)
DAYS_IN_WORDS = _words(rf"\b{NUMBER}(?:[\s-]+(?:and|one|{NUMBER}))*[\s-]+days\b")
EMAIL = _words(r"\S+@\S+")
LINK = _words(r"https?:", r"www\.", r"\b[a-z0-9-]+\.[a-z]{2,}\b")
PHONE = _words(r"(?:\d[\s().-]*){7,}")
ONLY_FOR_REGULAR = _words(r"\b(?:loyal|regular)\w*", r"\bv\.?i\.?p\b", r"\bvalued members?\b")


def _found(pattern: re.Pattern, text: str) -> list[str]:
    return [match.group() for match in pattern.finditer(text)]


def check_draft(subject: str, body: str, buyer_type: BuyerType, days_quiet: int) -> list[str]:
    """Return the problems in plain words. An empty list means the draft is fine."""
    problems = []

    # NFKC turns look-alike characters into normal ones, such as a wide percent sign.
    # One space everywhere, so a line break cannot hide a phrase.
    def clean(text):
        return " ".join(unicodedata.normalize("NFKC", text).split())

    text = clean(f"{subject}\n{body}")

    if PLACEHOLDER not in body:
        problems.append(f"{PLACEHOLDER} is missing from the body")
    if re.search(r"[{}\[\]<>]", text.replace(PLACEHOLDER, "")):
        problems.append("there is another placeholder or bracket")

    offers = [m.group() for m in PERCENT.finditer(text) if m.group(1).lower() not in ALLOWED_PERCENTS]
    offers += _found(OTHER_OFFER, text)
    if offers:
        problems.append(f"offer other than {DISCOUNT_PERCENT}% off: {', '.join(offers)}")
    if not OUR_OFFER.search(clean(body)):
        problems.append(f'the body does not say "{DISCOUNT_PERCENT}% off"')
    # Do not repeat the customer's number of days, because this text goes to the LLM
    pressure = [p if str(days_quiet) not in p else "a number of days" for p in _found(PRESSURE, text)]
    if pressure:
        problems.append(f"deadline, date or pressure: {', '.join(pressure)}")

    # "10%" is our offer, not a number of days
    if re.search(rf"(?<![\d.,]){days_quiet}(?!\d|\s*%)", text) or DAYS_IN_WORDS.search(text):
        problems.append("the exact number of days since the last order is mentioned")

    if EMAIL.search(text):
        problems.append("there is an email address")
    if LINK.search(EMAIL.sub("", text)):
        problems.append("there is a link")
    if PHONE.search(text):
        problems.append("there is a phone number")

    if buyer_type != "regular" and (words := _found(ONLY_FOR_REGULAR, text)):
        problems.append(f"words that do not fit this buyer: {', '.join(words)}")

    if "\n" in subject or "\r" in subject:
        problems.append("the subject has more than one line")
    for name, value, (low, high) in (("subject", subject, SUBJECT_LENGTH), ("body", body, BODY_LENGTH)):
        if not low <= len(value.strip()) <= high:
            problems.append(f"the {name} has {len(value.strip())} characters, allowed is {low} to {high}")
    return problems
