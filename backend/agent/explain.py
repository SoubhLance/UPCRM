"""Says in simple words what is wrong with a draft, and where. For the people who edit it.

The rules are only in agent/checks.py. This file gives each rule a text and finds the words.
"""
import re
import unicodedata

from agent.checks import MESSAGE_LENGTH, MESSAGE_SENTENCES, SUBJECT_LENGTH, Issue, email_issues
from agent.state import Draft, PickedCustomer, TemplateCopy

PERCENT_SIGN = re.compile(r"(?:\d+(?:[.,]\d+)?)?%")
LIMITS = {"subject": SUBJECT_LENGTH, "message": MESSAGE_LENGTH}


def _text(issue: Issue, word: str, draft: Draft, days: int) -> str:
    """What to do about it. word is empty if the rule is not about certain words."""
    remove = "Remove these words." if " " in word else "Remove this word."
    texts = {
        "recent": f"this customer has been quiet for {days} days. {remove}",
        "absence": f"this customer ordered only {days} days ago, so do not write as if they were away. {remove}",
        "days": f"do not say how many days it has been. {remove}",
        "offer": "the offer is added for you, and no other offer is allowed. Remove this.",
        "discount": "the offer is added for you, so the message cannot talk about it. Remove this.",
        "pressure": f"no dates, deadlines or pressure. {remove}",
        "email": "email addresses are not allowed. Remove it.",
        "link": "links are not allowed. Remove it. If it is the end of a sentence, add a space after the full stop.",
        "space": "Add a space after the full stop.",
        "phone": "phone numbers are not allowed. Remove it.",
        "bracket": "brackets are not allowed. Remove it.",
        "regular": f"this customer does not order often, so this does not fit. {remove}",
        "greeting": f"the greeting and the last lines are added for you. {remove}",
        "reply": f"do not ask the customer to answer. {remove}",
        "together": f"we do not know how long they have been a customer. {remove}",
        "products": f"we cannot promise anything about products. {remove}",
        "style": "this word sounds like an advert. Use a simpler one.",
        "line": "Write the subject on one line.",
        "fixed": "this line is added for you. Remove it." if word else "A fixed part of the email is missing.",
    }
    if issue.kind == "length":
        (low, high), size = LIMITS[issue.where], len(draft[issue.where].strip())
        return (f"The {issue.where} is too short. Write at least {low} characters, now it has {size}." if size < low
                else f"The {issue.where} is too long. Write at most {high} characters, now it has {size}.")
    if issue.kind == "sentences":
        low, high = MESSAGE_SENTENCES
        if not draft["message"].strip().endswith((".", "!", "?")):
            return f"Write {low} or {high} full sentences, and end the last one with a full stop."
        return f"Write {low} or {high} full sentences."
    return texts.get(issue.kind, issue.problem)


def _places(field: str, raw: str, word: str) -> list[dict]:
    """Where the word is in the text as it was typed. The rules look at a cleaned text, see find_issues."""
    clean, starts = "", []
    for i, letter in enumerate(raw):
        for c in unicodedata.normalize("NFKC", letter):
            if not c.isspace():
                clean += c
            elif clean and clean[-1] != " ":
                clean += " "
            else:
                continue
            starts.append(i)

    def for_browser(i: int) -> int:
        """JavaScript counts an emoji as two."""
        return len(raw[:i].encode("utf-16-le")) // 2

    before, after = r"(?<!\w)" if word[0].isalnum() else "", r"(?!\w)" if word[-1].isalnum() else ""
    return [{"field": field, "start": for_browser(starts[m.start()]), "end": for_browser(starts[m.end() - 1] + 1)}
            for m in re.finditer(before + re.escape(word) + after, clean)]


def _is_inside(place: dict, other: dict) -> bool:
    return (place["field"] == other["field"] and other["start"] <= place["start"] and place["end"] <= other["end"]
            and other["end"] - other["start"] > place["end"] - place["start"])


def explain(draft: Draft, customer: PickedCustomer, template: TemplateCopy | None) -> list[dict]:
    """One entry for each problem word, or for each problem that is not about certain words.

    The list is empty only if the draft breaks no rule.
    """
    found: dict[tuple[str, str], dict] = {}
    for issue in email_issues(draft, customer, template):
        fields = ("subject", "message") if issue.where == "both" else (issue.where,)
        # The full stop after a phone number or an address is not a part of it
        words = [w.strip().rstrip(".,;:!?") or w for w in issue.words]
        if "%" in words:  # show the whole "30%". The rules leave the number out, because the LLM reads them
            words = [w for w in words if w != "%"] + PERCENT_SIGN.findall("\n".join(draft[f] for f in fields))
        for word in words or [""]:
            text = _text(issue, word, draft, customer["days_quiet"])
            places = [p for field in fields for p in _places(field, draft[field], word)] if word else []
            entry = found.setdefault((word, text), {"word": word, "text": text, "places": []})
            entry["places"] += [p for p in places if p not in entry["places"]]

    # "%" in "30%" needs no explanation of its own
    everything = [p for entry in found.values() for p in entry["places"]]
    explained: list[dict] = []
    marked: list[dict] = []
    for entry in found.values():
        places = [p for p in entry["places"] if p not in marked and not any(_is_inside(p, other) for other in everything)]
        if places or not entry["places"]:
            explained.append({**entry, "places": places})
            marked += places
    # In the order of the text, and what is not about certain words at the end
    return sorted(explained, key=lambda e: min(((p["field"] != "subject", p["start"]) for p in e["places"]), default=(2, 0)))
