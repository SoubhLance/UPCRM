"""The copilot: a chat that looks things up and prepares plans. It cannot start, approve or send anything.

The LLM only chooses a tool and its input. Every number, table, refusal and plan in the answer
is written by code. The LLM's own words are shown only if they state no facts, see _is_safe.
"""
import asyncio
import json
import logging
import re
from datetime import timedelta
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func

from agent import offers, plans, runs
from agent.at_risk import best_to_email, group_counts
from agent.checks import EMAIL
from agent.groups import Group
from agent.nodes import TOP_N
from agent.offers import MAX_PERCENT_OFF
from agent.sending import QUIET_DAYS, _now, _session
from agent.templates import TemplateConflict, TemplateNotFound, list_templates
from database import SessionLocal
from models import CopilotChat, Customer
from services.ai_agent import CopilotUnavailable, call_llm_with_fallback
from services.segmentation_service import (INACTIVE_AFTER_DAYS, KNOWN_LABELS, RULE_SEGMENTS, AudienceFilters,
                                           apply_filters)

logger = logging.getLogger(__name__)

MAX_STEPS = 6
MAX_LISTED = 20
MAX_MESSAGES = 20  # what the copilot remembers: 10 questions and their answers
MAX_CHARACTERS = 16_000
KEEP_HOURS = 24

# --- What code says ---

HELP = ("I am not sure what you need. I can:\n"
        "- count the customers at risk\n"
        f"- show up to {MAX_LISTED} customers to win back first\n"
        "- list the offer templates\n"
        f"- prepare a plan to write to up to {TOP_N} customers\n\n"
        "I cannot approve or send emails.")
STOPPED = "The AI service stopped answering, so this answer may not be complete."
TOO_MANY_STEPS = "I stopped, because this took too many steps. Please ask for one thing at a time."
FORGOTTEN = "I no longer have the earlier part of this chat, so I start fresh."

CANNOT = {
    "send_without_approval": "I cannot send emails without approval. A person must read and approve every email on "
                             "**Email approval**. This stops wrong emails from going out.",
    "email_everyone": f"I cannot email everyone. One run has at most {TOP_N} customers, because a person reads every "
                      "email first. Ask me for the best ones, for example \"Show the top 5\".",
    "start_approve_or_send": "I cannot start, approve or send anything. Click **Start** on a plan that I show you, then "
                             "approve each email on **Email approval**.",
    "change_last_day": "I cannot change the last valid day. It comes from the template, and an admin can change it on "
                       "**Offer templates**.",
    "discount_code": "I cannot give out discount codes, because the shop has none. The offer is a line in the email.",
    "no_fitting_template": "There is no template for that occasion. Add one on **Offer templates**, or choose one of "
                           "these:",
    "campaigns": "I do not work with campaigns. Their results on **Campaigns** are simulated, and no customer gets a "
                 "message from them. Only **Email approval** sends real emails.",
    "something_else": HELP,
}
Reason = Literal["send_without_approval", "email_everyone", "start_approve_or_send", "change_last_day",
                 "discount_code", "no_fitting_template", "campaigns", "something_else"]


class Refused(Exception):
    """Not allowed or not possible. The text goes to the person as it is, and the turn ends."""


class BadInput(Exception):
    """The LLM used a tool in a wrong way. The text goes back to the LLM, so it can fix it or ask."""


# --- Tools ---

FILTERS = {
    "days_inactive_min": {"type": "integer", "description": f"More than this many days since the last order. Inactive means {INACTIVE_AFTER_DAYS}"},
    "days_inactive_max": {"type": "integer", "description": "At most this many days since the last order"},
    "segment": {"type": "string", "description": "Segment name: " + "/".join([*RULE_SEGMENTS, *sorted(KNOWN_LABELS)])},
    "channel_preference": {"type": "string", "description": "whatsapp/sms/email"},
    "min_total_spent": {"type": "number", "description": "Minimum total amount spent"},
    "max_total_spent": {"type": "number", "description": "Maximum total amount spent"},
    "favorite_category": {"type": "string", "description": "Home/Electronics/Books/Clothing"},
    "churn": {"type": "integer", "description": "Churn label in the data: 0 = no, 1 = churned"},
}


def _tool(name: str, description: str, properties: dict, required: tuple = ()) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(required)},
    }}


GROUP = {"type": "string", "enum": ["critical", "high", "other"]}
# There is no tool that starts, approves or sends, and there must not be one.
TOOLS = [
    _tool("count_at_risk", "How many customers are at risk, per group.", {}),
    _tool("list_customers", "The best customers to win back who can be emailed now, best first.", {
        "count": {"type": "integer", "description": f"How many, from 1 to {MAX_LISTED}"},
        "group": {**GROUP, "description": "Only this group. Leave it out for all groups"},
    }, ("count",)),
    _tool("list_offer_templates", "Show the offer templates with their offers and last days.", {}),
    _tool("prepare_plan", "Prepare a plan to write win-back emails. Nothing starts: the user gets a card with a Start "
                          "button. If the user typed an offer, pass it exactly as typed.", {
        "who": {"type": "string", "enum": ["last_shown", "these_ids", "everyone"],
                "description": '"them" means last_shown: exactly the customers shown last'},
        "customer_ids": {"type": "array", "items": {"type": "integer"},
                         "description": "Only with these_ids: IDs the user typed, or some of the customers shown last"},
        "template_id": {"type": "integer", "description": "The template for the occasion the user asked for"},
        "percent_parts": {"type": "array", "items": {"type": "integer"},
                          "description": 'Every percentage as the user typed it. "25 plus 25 percent" is [25, 25]. '
                                         "Never add them up and never lower them"},
        "money_off": {"type": "integer", "description": "For an offer like $10 off above $50: 10"},
        "free_delivery": {"type": "boolean", "description": "For free delivery above an order amount"},
        "order_above": {"type": "integer", "description": "The order amount for money_off or free_delivery"},
        "ignore_typed_offer": {"type": "boolean", "description": "Only if the user mentions an offer but wants the "
                                                                 "template's own offers"},
    }, ("who", "template_id")),
    _tool("cannot_do", "Tell the user that something is not possible. Use it for these reasons.",
          {"reason": {"type": "string", "enum": list(CANNOT)}}, ("reason",)),
    _tool("count_shop_customers", "Count customers of the All customers page with these filters. This is other data "
                                  "than the customers at risk, use it only for questions about inactive customers, "
                                  "segments, spending, categories or channels.", FILTERS),
]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListInput(_Input):
    count: int
    group: Optional[Group] = None


class PlanInput(_Input):
    who: Literal["last_shown", "these_ids", "everyone"]
    template_id: int
    customer_ids: list[int] = Field(default_factory=list)
    percent_parts: list[int] = Field(default_factory=list)
    money_off: Optional[int] = None
    free_delivery: bool = False
    order_above: Optional[int] = None
    ignore_typed_offer: bool = False


class CannotInput(_Input):
    reason: Reason


# --- An offer typed in the chat. The LLM reads it, and code checks it against what was typed ---

_NUMBER = r"\d+(?:\.\d+)?"
_PERCENT = r"(?:%|percent\b|per cent\b|pct\b)"
_SUM = re.compile(rf"(?<![\w.]){_NUMBER}\s*{_PERCENT}?(?:\s*(?:\+|plus\b)\s*{_NUMBER}\s*{_PERCENT}?)*", re.IGNORECASE)


def typed_percents(text: str) -> list[list[str]]:
    """"25 plus 25 percent" gives [["25", "25"]]. A number alone counts only with a percent sign or word."""
    found = []
    for match in _SUM.finditer(text):
        numbers = re.findall(_NUMBER, match[0])
        if len(numbers) > 1 or re.search(_PERCENT, match[0], re.IGNORECASE):
            found.append(numbers)
    return found


def _was_typed(parts: list[int], texts: list[str]) -> bool:
    """texts: what the user wrote, the newest last. Only the newest offer counts."""
    wanted = [str(part) for part in parts]
    for text in reversed(texts):
        if typed := typed_percents(text):
            return wanted in typed or wanted == [number for numbers in typed for number in numbers]
        if text is texts[-1] and len(wanted) == 1 and wanted[0] in re.findall(_NUMBER, text):
            return True  # "make it 30"
    return False


def _numbers(texts: list[str]) -> set[str]:
    return {number for text in texts for number in re.findall(r"\d+", text.replace(",", ""))}


def _typed_offer(wanted: PlanInput, texts: list[str]) -> dict | None:
    """The offer for this run, or None for the template's own offers."""
    kinds = [bool(wanted.percent_parts), wanted.money_off is not None, wanted.free_delivery]
    if sum(kinds) > 1:
        raise BadInput("One plan has one kind of offer. Ask the user which one.")
    if wanted.percent_parts:
        if not _was_typed(wanted.percent_parts, texts):
            raise BadInput("percent_parts must be exactly the percentages the user typed last, in digits. "
                           "If they are not clear, ask the user.")
        return {"type": "percent", "percent": sum(wanted.percent_parts)}
    if any(kinds):
        amounts = [n for n in (wanted.money_off, wanted.order_above) if n is not None]
        if wanted.order_above is None or not {str(n) for n in amounts} <= _numbers(texts):
            raise BadInput("Use only amounts the user typed. order_above is needed too. Ask the user for what is missing.")
        if wanted.free_delivery:
            return {"type": "free_delivery", "above": wanted.order_above}
        return {"type": "money_off", "amount": wanted.money_off, "above": wanted.order_above}
    if typed_percents(texts[-1]) and not wanted.ignore_typed_offer:
        raise BadInput("The user typed an offer. Pass it in percent_parts, or set ignore_typed_offer if the user "
                       "wants the template's own offers.")
    return None


# --- The words the LLM may say itself ---

# Numbers, codes, days, links and claims about what was done. Only code may say these.
_FACTS = re.compile(
    r"\d|%|@|https?:|www\.|\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|dozens?|"
    r"hundreds?|thousands?|millions?|percent|half|codes?|coupons?|vouchers?|deadlines?|expires?|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|tonight|sent|sending|emailed|mailed|approved|started|"
    r"launched|scheduled|delivered|done)\b", re.IGNORECASE)
CORRECTION = ("Your text was not shown. Do not write numbers, dates, codes or claims about what was done. Use a tool, "
              "or ask one short question without numbers.")


def _is_safe(words: str) -> bool:
    return bool(words) and len(words) <= 500 and not _FACTS.search(words)


# --- One question and its answer ---

def _cell(text: str) -> str:
    return text.replace("|", "/")


def _count(number: int, one: str) -> str:
    return f"{number:,} {one if number == 1 else one + 's'}"


def _usable_templates() -> list[dict]:
    return [t for t in list_templates() if not t["archived"] and not t["expired"]]


def _template_names() -> str:
    names = [f"- {t['name']} ({t['occasion']})" for t in _usable_templates()]
    return "\n".join(names) or "No template can be used now. Add one on **Offer templates**."


class Turn:
    """What happens for one message. parts has the texts for the answer, all written by code."""

    def __init__(self, texts: list[str], shown: list[int], admin: str):
        self.texts, self.shown, self.admin = texts, shown, admin
        self.parts: list[str] = []
        self.plan: dict | None = None
        self.over = False  # nothing more to do, the LLM is not asked again

    def say(self, text: str) -> None:
        if text not in self.parts:
            self.parts.append(text)

    def use(self, name: str, arguments: str) -> str:
        """Run one tool. Returns what the LLM gets to read."""
        tool = {"count_at_risk": self.count_at_risk, "list_customers": self.list_customers,
                "list_offer_templates": self.list_offer_templates, "prepare_plan": self.prepare_plan,
                "cannot_do": self.cannot_do, "count_shop_customers": self.count_shop_customers}.get(name)
        if tool is None:
            return "Error: unknown tool"
        try:
            values = json.loads(arguments or "{}") or {}
            return tool(**values) if isinstance(values, dict) else "Error: the input must be an object"
        except ValidationError as error:
            fields = ", ".join(str(e["loc"][0]) for e in error.errors() if e["loc"])
            return f"Error: wrong input for {fields}"
        except (BadInput, TypeError, json.JSONDecodeError) as error:
            return f"Error: {error if isinstance(error, BadInput) else 'wrong input'}"
        except Refused as error:
            self.say(str(error))
            self.over = True
            return "Refused. The user can see why."

    def count_at_risk(self) -> str:
        counts = group_counts()
        at_risk = counts["critical"] + counts["high"]
        self.say(
            f"**{_count(at_risk, 'customer')} {'is' if at_risk == 1 else 'are'} at risk.** They are in the group "
            "Critical or High.\n\n"
            "| Group | Customers | Meaning |\n| --- | ---: | --- |\n"
            f"| Critical | {counts['critical']:,} | High risk and quiet for over 180 days |\n"
            f"| High | {counts['high']:,} | High risk, or quiet for over 180 days |\n"
            f"| Other | {counts['other']:,} | Everyone else |")
        return "The numbers are shown."

    def list_customers(self, **values) -> str:
        wanted = ListInput(**values)
        if not 1 <= wanted.count <= MAX_LISTED:
            raise Refused(f"I can show from 1 to {MAX_LISTED} customers. The **At risk** page has all of them.")
        customers, left_out = best_to_email(wanted.count, wanted.group)
        self.shown[:] = [c["customer_id"] for c in customers]
        if not customers:
            self.say("There is no customer who can be emailed now in this group.")
            return "Nobody was found."
        where = f" in the group {wanted.group.capitalize()}" if wanted.group else ""
        rows = "\n".join(
            f"| {c['customer_id']} | {c['group'].capitalize()} | {c['days_quiet']:,} | {c['orders']:,} | "
            f"{(c['last_email_status'] or 'none').replace('_', ' ').capitalize()} |" for c in customers)
        text = (f"**The {_count(len(customers), 'customer')} to win back first{where}.** All of them can be emailed now.\n\n"
                "| Customer | Group | Days quiet | Orders | Last email |\n| --- | --- | ---: | ---: | --- |\n" + rows)
        if left_out:
            numbers = ", ".join(map(str, left_out[:10])) + (" and more" if len(left_out) > 10 else "")
            text += (f"\n\n{_count(len(left_out), 'customer')} {'was' if len(left_out) == 1 else 'were'} left out, because they were emailed in the last "
                     f"{QUIET_DAYS} days: {numbers}.")
        else:
            text += f"\n\nNobody was left out because of an email in the last {QUIET_DAYS} days."
        self.say(text)
        return f"The customers are shown: {self.shown}"

    def list_offer_templates(self) -> str:
        lines = [f"| {_cell(t['name'])} | {_cell(t['occasion'])} | {t['offer_texts']['critical']} | "
                 f"{t['offer_texts']['high']} | {t['offer_texts']['other']} | "
                 f"{t['valid_until'] or 'None'}{', expired' if t['expired'] else ''} |"
                 for t in list_templates() if not t["archived"]]
        if not lines:
            raise Refused("There are no templates. Add one on **Offer templates**.")
        self.say("**The offer templates.** The group of a customer decides the offer.\n\n"
                 "| Template | Occasion | Critical | High | Other | Last day |\n| --- | --- | --- | --- | --- | --- |\n"
                 + "\n".join(lines))
        return "The templates are shown."

    def _chosen(self, wanted: PlanInput) -> list[int]:
        """Exact IDs only: the customers shown last, or IDs the user typed."""
        if wanted.who == "everyone":
            raise Refused(CANNOT["email_everyone"])
        if wanted.who == "last_shown":
            if not self.shown:
                raise BadInput("No customers were shown in this chat. Ask the user which customers.")
            chosen = self.shown
        else:
            chosen = wanted.customer_ids
            typed = _numbers(self.texts)
            if not chosen or any(n not in self.shown and str(n) not in typed for n in chosen):
                raise BadInput("Use only IDs that the user typed or that were shown. Ask the user which customers.")
        if len(chosen) > TOP_N:
            raise Refused(f"These are {len(chosen)} customers, and one run has at most {TOP_N}. Ask me for the top "
                          f"{TOP_N}, or type the IDs you want.")
        return list(chosen)

    def prepare_plan(self, **values) -> str:
        wanted = PlanInput(**values)
        offer = _typed_offer(wanted, self.texts)
        try:
            offer = offer and offers.check_offer(offer)
        except ValueError as error:
            raise Refused(f"I cannot make this plan. {error}.") from None
        chosen = self._chosen(wanted)
        try:
            self.plan = plans.prepare_plan(chosen, wanted.template_id, offer, wanted.percent_parts, self.admin)
        except TemplateNotFound:
            raise BadInput("There is no template with this ID") from None
        except TemplateConflict as error:
            raise Refused(f"I cannot make this plan. {error}.\n\nYou can change the last day on **Offer templates**, or "
                          f"use one of these:\n{_template_names()}") from None
        except (runs.BadAnswer, runs.RunConflict) as error:
            raise Refused(f"I cannot make this plan. {error}.") from None
        self.shown[:] = [c["customer_id"] for c in self.plan["customers"]]
        self.over = True
        self.say("Here is the plan. Nothing starts until you click **Start**, and you approve every email after that.")
        return "The plan is shown."

    def cannot_do(self, **values) -> str:
        reason = CannotInput(**values).reason
        raise Refused(CANNOT[reason] + (f"\n{_template_names()}" if reason == "no_fitting_template" else ""))

    def count_shop_customers(self, **values) -> str:
        filters = AudienceFilters(**values)
        with SessionLocal() as db:
            try:
                query = db.query(func.count(Customer.customer_id), func.avg(Customer.total_spent))
                number, average = apply_filters(db, query, filters).one()
            except ValueError as error:  # an unknown segment
                raise BadInput(str(error)) from None
        used = ", ".join(f"{name.replace('_', ' ')}: {str(value).replace('_', ' ')}"
                         for name, value in filters.model_dump(exclude_none=True).items())
        self.say(f"**{_count(number, 'customer')}** on the **All customers** page"
                 + (f" with {used}." if used else ".")
                 + (f" They spent ${average or 0:,.0f} on average." if number else "")
                 + " This is other data than the customers at risk.")
        return "The number is shown."


def _system_prompt(shown: list[int]) -> str:
    today = offers.today()
    templates = "\n".join(
        f"- ID {t['template_id']}: {json.dumps(t['name'], ensure_ascii=False)}, "
        f"occasion {json.dumps(t['occasion'], ensure_ascii=False)}" + (", expired" if t["expired"] else "")
        for t in list_templates() if not t["archived"])
    return f"""You help the admin of a shop to win back customers. You choose tools, and code shows their results.

Today is {today:%A}, {today.isoformat()}.
Customers shown last: {', '.join(map(str, shown)) or 'none'}. "Them", "these" and "they" mean exactly these.
Templates:
{templates or '- none'}

Rules:
- Use a tool for every question about customers, numbers or templates. The user sees the result, so never repeat it.
- Never write numbers, percentages, dates, codes or links yourself, and never say that something was sent or started.
- To write to customers use prepare_plan. Choose the template whose occasion the user asked for, also if it is expired:
  code then explains it. If no template fits the occasion, use cannot_do.
- If the user names no occasion and no template, ask which one. If it is not clear which customers, ask. Do not guess.
  Ask one short question without numbers.
- You cannot start, approve or send. For that, for sending without approval, for all customers at once, for codes, for
  another last day and for campaigns use cannot_do.
- When a tool showed what the user wanted, reply with OK only."""


def _ask_llm(messages: list[dict], shown: list[int]) -> dict:
    return asyncio.run(call_llm_with_fallback(messages, tools_schema=TOOLS, system_prompt=_system_prompt(shown)))


def _run_turn(turn: Turn, messages: list[dict]) -> None:
    corrected = False
    for _ in range(MAX_STEPS):
        try:
            reply = _ask_llm(messages, turn.shown)
        except CopilotUnavailable:
            if not turn.parts:
                raise
            turn.say(STOPPED)
            return
        calls, words = reply.get("tool_calls"), (reply.get("content") or "").strip()
        if calls:
            messages.append(reply)
            for call in calls:
                name = call["function"]["name"]
                logger.info("Copilot tool: %s", name if name in {t["function"]["name"] for t in TOOLS} else "unknown")
                result = "Not used, the answer is ready." if turn.over else turn.use(name, call["function"]["arguments"])
                messages.append({"role": "tool", "tool_call_id": call["id"], "name": name, "content": result})
            if turn.over:
                return
        elif turn.parts:
            if words.endswith("?") and _is_safe(words):
                turn.say(words)
            return
        elif _is_safe(words) and words.strip(".! ").upper() != "OK":
            turn.say(words)
            return
        elif corrected:
            turn.say(HELP)
            return
        else:
            corrected = True
            messages += [{"role": "assistant", "content": words or "(nothing)"}, {"role": "user", "content": CORRECTION}]
    turn.say(TOO_MANY_STEPS)


# --- What the copilot remembers ---

def _load(chat_id: str | None, admin: str) -> CopilotChat | None:
    if not chat_id:
        return None
    with _session() as db:
        chat = db.get(CopilotChat, chat_id)
    fresh = chat and chat.created_by == admin and chat.updated_at >= _now() - timedelta(hours=KEEP_HOURS)
    return chat if fresh else None


def _shortened(messages: list[dict]) -> list[dict]:
    """The newest messages that fit. Always whole pairs of a question and its answer."""
    messages = messages[-MAX_MESSAGES:]
    while len(messages) > 2 and sum(len(m["content"]) for m in messages) > MAX_CHARACTERS:
        messages = messages[2:]
    return messages


def _save(chat_id: str, admin: str, messages: list[dict], shown: list[int]) -> None:
    with _session() as db:
        db.query(CopilotChat).filter(CopilotChat.updated_at < _now() - timedelta(hours=KEEP_HOURS)).delete()
        db.merge(CopilotChat(chat_id=chat_id, created_by=admin, updated_at=_now(),
                             messages=json.dumps(_shortened(messages)), shown=json.dumps(shown)))
        db.commit()


def _plan_in_words(plan: dict) -> str:
    """For the memory, so "make it 30 percent" keeps the customers and the template."""
    return (f"\n[Plan shown: customers {', '.join(str(c['customer_id']) for c in plan['customers'])}, "
            f"template {json.dumps(plan['template_name'], ensure_ascii=False)}, "
            f"offer {plan['chat_offer'] or 'from the template'}]")


def chat(text: str, chat_id: str | None, admin: str) -> dict:
    """Answer one message. Raises CopilotNotConfigured or CopilotUnavailable if the LLM does not answer."""
    text = EMAIL.sub("(email address)", text)  # it is not needed, so the LLM and the database never get it
    saved = _load(chat_id, admin)
    history = json.loads(saved.messages) if saved else []
    messages = [*history, {"role": "user", "content": text}]
    turn = Turn([m["content"] for m in messages if m["role"] == "user"], json.loads(saved.shown) if saved else [], admin)

    _run_turn(turn, list(messages))

    answer = "\n\n".join(([FORGOTTEN] if chat_id and not saved else []) + turn.parts)
    new_id = saved.chat_id if saved else runs.new_id()
    remembered = answer + (_plan_in_words(turn.plan) if turn.plan else "")
    _save(new_id, admin, [*messages, {"role": "assistant", "content": remembered}], turn.shown)
    return {"chat_id": new_id, "text": answer, "plan": turn.plan}
