"""Rules for a draft, in plain Python. An LLM can break its own rules, this code cannot.

The rules are strict on purpose: a wrong rejection costs one redraft, a wrong pass could reach a customer.
The problem texts go back to the LLM for the redraft, so they must not contain customer details.
"""
import re
import unicodedata

from agent.drafting import DISCOUNT_PERCENT, OFFER_LINE, OPT_OUT_LINE, PLACEHOLDER, build_body
from agent.state import BuyerType

SUBJECT_LENGTH = (5, 80)  # characters
MESSAGE_LENGTH = (40, 400)
MESSAGE_SENTENCES = (2, 3)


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
_AMOUNT = rf"(?:\d+|one|{NUMBER}|a few|a couple(?: of)?)"
_TIME_UNIT = r"(?:minutes?|hours?|days?|weeks?)"
TIME_LEFT = _words(  # "only 2 days left"
    rf"\b{_AMOUNT} (?:more )?{_TIME_UNIT} (?:(?:is|are) )?(?:left|remain(?:s|ing)?|to go)\b",
    rf"\b(?:only|just) {_AMOUNT} (?:more )?{_TIME_UNIT}\b(?! ago)", rf"\bonly {_AMOUNT} left\b",
)
DAYS_IN_WORDS = _words(rf"\b{NUMBER}(?:[\s-]+(?:and|one|{NUMBER}))*[\s-]+days\b")
EMAIL = _words(r"\S+@\S+")
LINK = _words(r"https?:", r"www\.", r"\b[a-z0-9-]+\.[a-z]{2,}\b")
PHONE = _words(r"(?:\d[\s().-]*){7,}")
ONLY_FOR_REGULAR = _words(r"\b(?:loyal|regular)\w*", r"\bv\.?i\.?p\b", r"\bvalued members?\b")

# Only for the message, the part the LLM writes. The code adds the facts.
GREETING_OR_SIGN_OFF = _words(
    r"^(?:hi|hello|hey|dear|greetings)\b", r"\bregards\b", r"\bsincerely\b", r"\bcheers\b",
    r"\b(?:best|warm|kind)(?:est)? wishes\b", r"\bshop team\b", r"\bthe team\b",
)
DISCOUNT_TALK = _words(
    r"%", r"\bper ?cents?\b", r"\bdiscount\w*", r"\boffers?\b", r"\b(?:sales?|deals?|promo\w*|savings?|save)\b",
    r"\b\w+ off\b", r"\bcheck ?out\b", r"\btill\b", r"\bappl(?:y|ies|ied|ying)\b", r"\bredeem\w*",
    r"\bclaim\w*", r"\b(?:your|the) account\b", r"\bcodes?\b",
)
ASKS_FOR_REPLY = _words(
    r"\brepl(?:y|ies|ied|ying)\b", r"\brespond\w*", r"\bwrite (?:to|back)\b", r"\b(?:let|tell) us\b",
    r"\bget in touch\b", r"\b(?:contact|email|message) us\b", r"\bdrop us\b", r"\bhear (?:from|back)\b",
)
TIME_TOGETHER = _words(
    r"\byears?\b", r"\bdecades?\b", r"\bover the (?:months|time)\b", r"\blong[\s-]*(?:time|standing)\b",
    r"\ball (?:this|these|that|those) (?:time|months)\b", r"\b(?:since|from) (?:the )?(?:start|beginning|day one)\b",
    r"\b(?:history|relationship|together)\b",
)
# They have been quiet for months, so anything about recent orders is false.
FALSE_TIME = _words(
    r"\b(?:recently|lately)\b", r"\brecent\b",
    r"\b(?:last|past) (?:week|weekend|month)\b", r"\byesterday\b", r"\bthe other day\b",
    r"\b(?:days?|weeks?|a month|one month) ago\b",
    r"\bjust (?:placed|ordered|bought|purchased|received)\b",
    r"\b(?:over|in|during|for) the (?:past|last) (?:few |couple of |several )?(?:days|weeks|months)\b",
    r"\b(?:past|last) (?:few|couple of|several) (?:days|weeks|months)\b",
    r"\bthese (?:past|last) (?:weeks|months)\b",
)
# "We have missed seeing your name come through lately" is about the shop missing them, so
# lately and recently are fine there. The words in between must not start a new thought or
# talk about an order: "we missed you and loved your orders lately" is still false.
_MISSING = r"(?:(?<!you )(?<!you have )(?<!you've )(?<!you\u2019ve )\bmiss(?:ed|ing)|\bwe(?: \w+)? miss)\b"
_NEW_THOUGHT = (
    r"(?:and|but|or|so|since|because|as|when|while|after|for|that|which|who|thank\w*|order\w*|purchas\w*"
    r"|buy\w*|bought|placed|parcels?|deliver\w*)\b"
)
MISSED_LATELY = _words(
    rf"{_MISSING}(?: (?!{_NEW_THOUGHT})[\w'\u2019-]+)* (?:lately|recently)\b",
    r"\b(?:lately|recently),? we(?: have|['\u2019]ve)?(?: been)?(?: really)? miss(?:ed|ing)?\b(?! (?:your|an|the) order)",
)
PRODUCTS_OR_STOCK = _words(
    r"\bnew(?:est|ly)?\b", r"\barriv\w*", r"\b(?:re)?stock\w*", r"\bcollections?\b", r"\branges?\b",
    r"\blaunch\w*", r"\bproducts?\b", r"\bitems?\b", r"\bselection\b", r"\blatest\b", r"\bjust (?:in|landed|added)\b",
    r"\bback in(?! (?:the |our )?shop\b)", r"\bseason\w*", r"\bfavou?rites?\b",
)
STYLE_WORDS = _words(r"\btruly\b", r"\bincredibl\w*", r"\bjourneys?\b", r"\bcommunity\b")


def _found(pattern: re.Pattern, text: str) -> list[str]:
    return [match.group() for match in pattern.finditer(text)]


def _false_times(text: str) -> list[str]:
    """Claims about recent orders. What is only about missing the customer is taken out first."""
    return _found(FALSE_TIME, MISSED_LATELY.sub(lambda m: re.sub(r"\b(?:lately|recently)\b", "", m.group(), flags=re.I), text))


def check_draft(
    subject: str, message: str, buyer_type: BuyerType, days_quiet: int, body: str | None = None
) -> list[str]:
    """Return the problems in plain words. An empty list means the draft is fine.

    message is the part the LLM (or a person) wrote. body is the whole email, built from it if not given.
    """
    if body is None:
        body = build_body(message)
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
    pressure = [p if str(days_quiet) not in p else "a number of days" for p in _found(PRESSURE, text) + _found(TIME_LEFT, text)]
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
    for name, value, (low, high) in (("subject", subject, SUBJECT_LENGTH), ("message", message, MESSAGE_LENGTH)):
        if not low <= len(value.strip()) <= high:
            problems.append(f"the {name} has {len(value.strip())} characters, allowed is {low} to {high}")

    if words := _false_times(clean(subject)):
        problems.append(f"a false claim about recent orders in the subject: {', '.join(words)}")

    # The fixed lines come from the code, once each
    for name, line in (("offer", OFFER_LINE), ("opt-out", OPT_OUT_LINE)):
        if body.count(line) != 1:
            problems.append(f"the {name} line must appear exactly once, found {body.count(line)}")

    problems += check_message(message)
    return problems


def check_message(message: str) -> list[str]:
    """Rules for the part the LLM writes: only the feeling, no facts."""
    text = " ".join(unicodedata.normalize("NFKC", message).split())
    problems = []
    sentences = re.findall(r"[^.!?]+[.!?]+", text)
    low, high = MESSAGE_SENTENCES
    if not low <= len(sentences) <= high or not text.endswith((".", "!", "?")):
        problems.append(f"the message must be {low} or {high} full sentences, found {len(sentences)}")
    if "{" in text or "}" in text:
        problems.append("the message has a placeholder, the code adds the greeting")
    if words := _false_times(text):
        problems.append(f"a false claim about recent orders: {', '.join(words)}")
    for pattern, what in (
        (GREETING_OR_SIGN_OFF, "greeting or sign-off in the message, the code adds them"),
        (DISCOUNT_TALK, "the message talks about the discount or how to use it, the code adds the offer line"),
        (ASKS_FOR_REPLY, "the message asks the customer to reply or get in touch"),
        (TIME_TOGETHER, "a claim about time together"),
        (PRODUCTS_OR_STOCK, "a claim about products, new arrivals or stock"),
        (STYLE_WORDS, "words to avoid"),
    ):
        if words := _found(pattern, text):
            problems.append(f"{what}: {', '.join(words)}")
    return problems
