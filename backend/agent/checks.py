"""Rules for a draft, in plain Python. An LLM can break its own rules, this code cannot.

The rules are strict on purpose: a wrong rejection costs one redraft, a wrong pass could reach a customer.
The problem texts go back to the LLM for the redraft, so they must not contain customer details,
and they must not say what this customer's offer is. agent/explain.py says the same to a person.
"""
import re
import unicodedata
from typing import Literal, NamedTuple

from agent.drafting import OPT_OUT_LINE, PLACEHOLDER, build_body, gets_greeting
from agent.offers import OLD_OFFER, offer_for, offer_line, offer_text, valid_line
from agent.state import BuyerType, Draft, PickedCustomer, TemplateCopy

SUBJECT_LENGTH = (5, 80)  # characters
MESSAGE_LENGTH = (40, 400)
MESSAGE_SENTENCES = (2, 3)


class Issue(NamedTuple):
    """One rule that a draft breaks."""
    kind: str  # the rule, agent/explain.py has a simple text for each
    problem: str  # for the LLM and the log
    words: tuple[str, ...] = ()  # the words that break it, as they are in the text
    where: Literal["both", "subject", "message"] = "both"


def _words(*patterns: str) -> re.Pattern:
    return re.compile("|".join(patterns), re.I)


NUMBER = (
    r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen"
    r"|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred)"
)
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"

PERCENT = _words(r"(\w+(?:[.,]\d+)?)[\s-]*(?:%|percent\b|per cent\b)")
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
# "a good week.hello" is a missing space and "shop.com" is a link. Both are refused, only the
# explanation is different. So an ending that is not in this list is no way around the rule.
LINK_ENDINGS = set(
    "com net org edu gov info biz app dev shop store online site website web link page blog xyz club live news "
    "top tech cloud space email world today life sale deals gift promo click agency company digital media "
    "studio group global market boutique fashion".split()
)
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
# The LLM does not know what they ordered or when, so it must not talk about recent orders.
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
# Wishes that are fine, although "new", "year" and "season" are not allowed in other places
WISHES = _words(r"\b(?:the )?new year\b", r"\bseason['\u2019]?s greetings\b", r"\b(?:festive|holiday) season\b")
# For customers who ordered not long ago
ABSENCE = _words(
    r"\bmiss(?:ed|es|ing)?\b", r"\ba (?:long |little |good |short )?while\b", r"\b(?:long|some) time\b", r"\bso long\b",
    r"\b(?:come|coming|came|welcome|welcoming|see|seeing|have|having|get|getting|win|be)(?: \w+)? back\b",
    r"\bbeen away\b", r"\breturn(?:ed|ing)?\b", r"\blost touch\b",
)
STYLE_WORDS = _words(r"\btruly\b", r"\bincredibl\w*", r"\bjourneys?\b", r"\bcommunity\b")


def _found(pattern: re.Pattern, text: str) -> list[str]:
    return [match.group() for match in pattern.finditer(text)]


def _is_missing_space(link: str) -> bool:
    """Not for a two-letter ending such as "it" or "us", because those are countries too. "week.We" is fine."""
    ending = link.rpartition(".")[2]
    if len(ending) == 2:
        return ending[0].isupper() and ending[1].islower()
    return ending.lower() not in LINK_ENDINGS


def _links(text: str) -> tuple[list[str], list[str]]:
    """(links, places where only the space after a full stop is missing)."""
    links, no_space = [], []
    for match in LINK.finditer(text):
        found, after = match.group(), text[match.end():match.end() + 2]
        # "http:", "www." and anything that goes on like an address, such as "a.hello/x" or "a.hello.uk"
        address = "." not in found.strip(".") or re.match(r"[/:?#@]|\.\w", after) or text[:match.start()].endswith(("/", "."))
        (no_space if not address and _is_missing_space(found) else links).append(found)
    return links, no_space


def _false_times(text: str) -> list[str]:
    """Claims about recent orders. What is only about missing the customer is taken out first."""
    return _found(FALSE_TIME, MISSED_LATELY.sub(lambda m: re.sub(r"\b(?:lately|recently)\b", "", m.group(), flags=re.I), text))


def offer_or_contact_words(text: str) -> list[str]:
    """What must not be in a text for the LLM, or the LLM would put it in the email."""
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    patterns = (PERCENT, OTHER_OFFER, DISCOUNT_TALK, PRESSURE, TIME_LEFT, EMAIL, LINK, PHONE, _words(r"[{}\[\]<>]"))
    found = [words.strip() for pattern in patterns for words in _found(pattern, text)]
    # Without words that are a part of another one, such as "%" in "40%"
    return [w for w in dict.fromkeys(found) if not any(w != other and w in other for other in found)]


def _own_offer(offer: dict) -> re.Pattern:
    """This customer's offer in words, such as "30% off". Not as a part of "130% off" or "up to 30% off"."""
    words = re.escape(offer_text(offer)).replace("%", r"\s?%")
    return _words(rf"(?<![\w.,$\u2013-])(?<!up to ){words}(?![\w%]|[.,]\d)")


def check_email(draft: Draft, customer: PickedCustomer, template: TemplateCopy | None) -> list[str]:
    """check_draft with this customer's own offer. template is this customer's copy in the run's state."""
    return [issue.problem for issue in email_issues(draft, customer, template)]


def email_issues(draft: Draft, customer: PickedCustomer, template: TemplateCopy | None) -> list[Issue]:
    return find_issues(
        draft["subject"], draft["message"], customer["buyer_type"], customer["days_quiet"], body=draft["body"],
        offer=offer_for(template, customer.get("group")), valid_until=template["valid_until"] if template else None,
        # Drafts from before templates were written with other rules
        hello=template is not None and gets_greeting(customer["days_quiet"]),
    )


def check_draft(
    subject: str, message: str, buyer_type: BuyerType, days_quiet: int, body: str | None = None,
    offer: dict = OLD_OFFER, valid_until: str | None = None, hello: bool = False,
) -> list[str]:
    """Return the problems in plain words. An empty list means the draft is fine. See find_issues."""
    return [issue.problem for issue in find_issues(subject, message, buyer_type, days_quiet, body, offer, valid_until, hello)]


def find_issues(
    subject: str, message: str, buyer_type: BuyerType, days_quiet: int, body: str | None = None,
    offer: dict = OLD_OFFER, valid_until: str | None = None, hello: bool = False,
) -> list[Issue]:
    """
    message is the part the LLM (or a person) wrote. body is the whole email, built from it if not given.
    offer is the only one allowed. hello: this customer gets a greeting, not a win-back email.
    """
    if body is None:
        body = build_body(message, offer, valid_until)
    issues: list[Issue] = []

    def add(kind: str, problem: str, words=(), where="both") -> None:
        issues.append(Issue(kind, problem, tuple(words), where))

    # NFKC turns look-alike characters into normal ones, such as a wide percent sign.
    # One space everywhere, so a line break cannot hide a phrase.
    def clean(text):
        return " ".join(unicodedata.normalize("NFKC", text).split())

    text = clean(f"{subject}\n{body}")
    fixed = [("offer", offer_line(offer)), ("opt-out", OPT_OUT_LINE)]
    if valid_until:
        fixed.append(("valid until", valid_line(valid_until)))
    # The rest is what the code did not write. The lines of the code have an offer and a date.
    rest = text
    for _, line in fixed:
        rest = rest.replace(clean(line), " ", 1)

    if PLACEHOLDER not in body:
        add("fixed", f"{PLACEHOLDER} is missing from the body")
    if brackets := re.findall(r"[{}\[\]<>]", text.replace(PLACEHOLDER, "")):
        add("bracket", "there is another placeholder or bracket", brackets)

    own = _own_offer(offer)
    not_own = own.sub(" ", rest)
    if offers := _found(PERCENT, not_own) + _found(OTHER_OFFER, not_own):
        add("offer", f"an offer other than the right one: {', '.join(offers)}", offers)
    if clean(offer_line(offer)) not in clean(body) and not own.search(clean(body)):
        add("fixed", "the body does not say the right offer")
    # Do not repeat the customer's number of days, because this text goes to the LLM
    if pressure := _found(PRESSURE, rest) + _found(TIME_LEFT, rest):
        told = [p if str(days_quiet) not in p else "a number of days" for p in pressure]
        add("pressure", f"deadline, date or pressure: {', '.join(told)}", pressure)

    # A number in the offer or in the last valid day is not a number of days
    if days := _found(re.compile(rf"(?<![\d.,]){days_quiet}(?!\d|\s*%)"), rest) + _found(DAYS_IN_WORDS, rest):
        add("days", "the exact number of days since the last order is mentioned", days)

    if addresses := _found(EMAIL, text):
        add("email", "there is an email address", addresses)
    links, no_space = _links(EMAIL.sub("", text))
    if links:
        add("link", "there is a link", links)
    if no_space:
        add("space", f"a space is missing after the full stop: {', '.join(no_space)}", no_space)
    if phones := _found(PHONE, rest):
        add("phone", "there is a phone number", phones)

    if buyer_type != "regular" and (words := _found(ONLY_FOR_REGULAR, text)):
        add("regular", f"words that do not fit this buyer: {', '.join(words)}", words)

    if "\n" in subject or "\r" in subject:
        add("line", "the subject has more than one line")
    for name, value, (low, high) in (("subject", subject, SUBJECT_LENGTH), ("message", message, MESSAGE_LENGTH)):
        if not low <= len(value.strip()) <= high:
            add("length", f"the {name} has {len(value.strip())} characters, allowed is {low} to {high}", where=name)

    if words := _false_times(clean(subject)):
        add("recent", f"a false claim about recent orders in the subject: {', '.join(words)}", words, "subject")

    if hello and (words := _found(ABSENCE, clean(f"{subject}\n{message}"))):
        add("absence", f"this customer ordered not long ago, so no words about missing them: {', '.join(words)}", words)

    # The fixed lines come from the code, once each
    for name, line in fixed:
        if body.count(line) != 1:
            add("fixed", f"the {name} line must appear exactly once, found {body.count(line)}", [clean(line)], "message")

    return issues + _message_issues(message)


def _message_issues(message: str) -> list[Issue]:
    """Rules for the part the LLM writes: only the feeling, no facts."""
    text = " ".join(unicodedata.normalize("NFKC", message).split())
    issues: list[Issue] = []

    def add(kind: str, problem: str, words=()) -> None:
        issues.append(Issue(kind, problem, tuple(words), "message"))

    sentences = re.findall(r"[^.!?]+[.!?]+", text)
    low, high = MESSAGE_SENTENCES
    if not low <= len(sentences) <= high or not text.endswith((".", "!", "?")):
        add("sentences", f"the message must be {low} or {high} full sentences, found {len(sentences)}")
    if "{" in text or "}" in text:
        add("bracket", "the message has a placeholder, the code adds the greeting", re.findall("[{}]", text))
    if words := _false_times(text):
        add("recent", f"a false claim about recent orders: {', '.join(words)}", words)
    for kind, pattern, what in (
        ("greeting", GREETING_OR_SIGN_OFF, "greeting or sign-off in the message, the code adds them"),
        ("discount", DISCOUNT_TALK, "the message talks about the discount or how to use it, the code adds the offer line"),
        ("reply", ASKS_FOR_REPLY, "the message asks the customer to reply or get in touch"),
        ("together", TIME_TOGETHER, "a claim about time together"),
        ("products", PRODUCTS_OR_STOCK, "a claim about products, new arrivals or stock"),
        ("style", STYLE_WORDS, "words to avoid"),
    ):
        if words := _found(pattern, WISHES.sub(" ", text)):
            add(kind, f"{what}: {', '.join(words)}", words)
    return issues
