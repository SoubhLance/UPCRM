"""The nodes. A node is a function: it gets the state and returns only the fields it changed."""
import logging
from collections import Counter

import pandas as pd
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from agent.checks import check_email
from agent.drafting import make_email, standard_text, write_emails
from agent.groups import group_of, risk_levels
from agent.offers import is_expired, offer_for, offer_text
from agent.sending import deliver, recently_emailed
from agent.state import BuyerType, Draft, PickedCustomer, Rewrite, TemplateCopy, WinBackState
from ml.rank_customers import PROCESSED, load_model, rank_customers

logger = logging.getLogger(__name__)

RETAIL_TEST = PROCESSED / "retail_test.csv"
TOP_N = 5
MAX_ATTEMPTS = 2  # the first draft and one redraft
MAX_REWRITES = 3  # how often a person can let the LLM write one draft again, also for another template
REASON_LENGTH = 200  # a reject reason is short


def buyer_type(orders: int) -> BuyerType:
    if orders == 1:
        return "one_time"
    return "occasional" if orders <= 4 else "regular"


def load_ranked() -> pd.DataFrame:
    """All customers ranked by the saved churn model, best first, with their risk and group.

    The risk compares a customer with all others, so nobody may be left out before this.
    """
    model, features = load_model()
    ranked = rank_customers(pd.read_csv(RETAIL_TEST, index_col="customer_id"), model, features, top_n=None)
    ranked = ranked.assign(risk=risk_levels(ranked["churn_score"]))
    return ranked.assign(group=[group_of(r, days) for r, days in zip(ranked["risk"], ranked["recency_days"])])


def as_customer(row) -> PickedCustomer:
    """One row of load_ranked().itertuples(), without spend and score.

    int() turns numpy numbers into plain Python ones, which are safe to save.
    """
    return {
        "customer_id": int(row.Index),
        "days_quiet": int(row.recency_days),
        "orders": int(row.frequency),
        "buyer_type": buyer_type(int(row.frequency)),
        "group": row.group,
    }


def pick(state: WinBackState) -> dict:
    """Choose the best customers to win back, using the saved churn model."""
    if state["customers"]:  # an admin chose them, see runs.make_chosen_plan
        return {}
    ranked = load_ranked()
    # Not again within 30 days of an email that was sent or maybe sent. Dry runs do not count.
    ranked = ranked.drop(index=list(recently_emailed()), errors="ignore")
    audience = state.get("audience", "all")
    if audience != "all":
        ranked = ranked[ranked["group"] == audience]
    # Everyone gets their own copy, so it can be changed for one customer
    copy = {"template": state["template"]} if state.get("template") else {}
    return {"customers": [{**as_customer(row), **copy} for row in ranked.head(TOP_N).itertuples()]}


def template_of(state: WinBackState, customer: PickedCustomer) -> TemplateCopy | None:
    """The customer's own template. Older runs have one for everyone, or none at all."""
    return customer.get("template", state.get("template"))


def _offer(template: TemplateCopy | None, customer: PickedCustomer) -> dict:
    """What make_email needs to know: this customer's offer and the last valid day."""
    return {"offer": offer_for(template, customer.get("group")),
            "valid_until": template["valid_until"] if template else None}


def draft(state: WinBackState) -> dict:
    """Write an email for everyone. The second time, only for the drafts that failed the check."""
    drafts = {d["customer_id"]: d for d in state["drafts"]}
    failed = {p["customer_id"]: p["problems"] for p in state["problems"]}
    todo = [c for c in state["customers"] if c["customer_id"] not in drafts or c["customer_id"] in failed]

    templates = [template_of(state, c) for c in todo]
    for customer, template, text in zip(todo, templates, write_emails(todo, failed, templates)):
        number = customer["customer_id"]
        # The LLM wrote the subject and the message, the code adds the offer
        email = {**text, **make_email(text["subject"], text["message"], **_offer(template, customer))}
        attempts = drafts[number]["attempts"] + 1 if number in drafts else 1
        drafts[number] = {"customer_id": number, **email, "attempts": attempts}
    # What we return replaces the old list, so the good drafts must be in it too
    return {"drafts": list(drafts.values())}


def check(state: WinBackState) -> dict:
    """Test every draft against the rules. No LLM here."""
    customers = {c["customer_id"]: c for c in state["customers"]}
    problems = []
    for d in state["drafts"]:
        customer = customers[d["customer_id"]]
        found = check_email(d, customer, template_of(state, customer))
        if found:
            problems.append({"customer_id": d["customer_id"], "problems": found})
    return {"problems": problems}


def needs_redraft(state: WinBackState) -> bool:
    """Not a node: the graph asks this after check, to choose where to go next."""
    failed = {p["customer_id"] for p in state["problems"]}
    return any(d["customer_id"] in failed and d["attempts"] < MAX_ATTEMPTS for d in state["drafts"])


def approve(state: WinBackState) -> dict:
    """Ask a person about the next undecided draft. One question each time this node runs.

    interrupt() pauses the run here and saves it. The run goes on when it is resumed with
    Command(resume=answer), and then interrupt() returns that answer. The node starts again
    from the top on resume, so everything before interrupt() must give the same result again.
    """
    decided = {d["customer_id"] for d in state["decisions"]}
    d = next(d for d in state["drafts"] if d["customer_id"] not in decided)
    customer = next(c for c in state["customers"] if c["customer_id"] == d["customer_id"])
    problems = next((p["problems"] for p in state["problems"] if p["customer_id"] == d["customer_id"]), [])

    template = template_of(state, customer)
    offer = _offer(template, customer)

    answer = interrupt({
        "customer_id": d["customer_id"], "buyer_type": customer["buyer_type"], "orders": customer["orders"],
        "days_quiet": customer["days_quiet"], "subject": d["subject"], "message": d["message"],
        "body": d["body"], "problems": problems,
        "group": customer.get("group"), "offer": offer_text(offer["offer"]), "valid_until": offer["valid_until"],
    })

    action = answer.get("action")
    decided_by = answer.get("decided_by", "terminal")  # the API adds the admin ID
    if action == "approve" and not problems and not is_expired(offer["valid_until"]):
        decision = {"customer_id": d["customer_id"], "decision": "approved", "reason": "",
                    "decided_by": decided_by}
        return {"decisions": [*state["decisions"], decision]}
    if action == "reject":
        reason = " ".join(str(answer.get("reason", "")).split())[:REASON_LENGTH]
        if reason:
            decision = {"customer_id": d["customer_id"], "decision": "rejected", "reason": reason,
                        "decided_by": decided_by}
            return {"decisions": [*state["decisions"], decision]}
    if action == "edit":
        # An edited draft goes through the same check. The code still builds the body.
        email = make_email(answer.get("subject", d["subject"]).strip(), answer.get("message", d["message"]).strip(),
                           **offer)
        edited = {**d, **email, "source": "edited"}
        return _with_draft(state, edited, customer, template)
    if wanted := _rewrite(answer, d, customer):
        return {"rewrite": wanted}
    # A draft with problems or an expired offer cannot be approved, and a reject needs a reason: ask again
    return {}


def _rewrite(answer: dict, d: Draft, customer: PickedCustomer) -> Rewrite | None:
    """What the rewrite node has to do, if this answer asks for it and it is allowed."""
    action, template, left = answer.get("action"), None, rewrites_left(d) > 0
    if action == "change_template" and answer.get("template") and customer.get("group"):
        template = answer["template"]
    elif action != "standard_text" and not (action == "write_again" and left):
        return None
    how = "ai" if left and action != "standard_text" else "standard"
    return {"customer_id": d["customer_id"], "how": how, "template": template}


def rewrites_left(d: Draft) -> int:
    return max(0, MAX_REWRITES - d.get("rewrites", 0))


def _with_draft(state: WinBackState, d: Draft, customer: PickedCustomer, template: TemplateCopy | None) -> dict:
    """The state with this draft instead of the old one, checked again. All other drafts stay as they are."""
    number = d["customer_id"]
    found = check_email(d, customer, template)
    others = [p for p in state["problems"] if p["customer_id"] != number]
    return {
        "drafts": [d if x["customer_id"] == number else x for x in state["drafts"]],
        "problems": others + ([{"customer_id": number, "problems": found}] if found else []),
    }


def rewrite(state: WinBackState) -> dict:
    """Write one draft again. A step of its own, so a run that stops here can be continued.

    It changes only this draft and never decides anything. After it approve asks about the draft again.
    """
    wanted = state["rewrite"]
    number = wanted["customer_id"]
    d = next(d for d in state["drafts"] if d["customer_id"] == number)
    customer = next(c for c in state["customers"] if c["customer_id"] == number)
    # Tell the LLM what was wrong, but only about its own text. A person can have typed the offer.
    problems = {}
    if d["source"] == "llm" and not wanted["template"]:
        problems = {p["customer_id"]: p["problems"] for p in state["problems"]}
    if wanted["template"]:
        customer = {**customer, "template": wanted["template"]}
    template = template_of(state, customer)

    used = d.get("rewrites", 0)
    if wanted["how"] == "ai":
        [text] = write_emails([customer], problems, [template], True)
        used += 1
    else:
        text = {**standard_text(customer), "source": "standard", "provider": ""}
    new = {**d, **text, **make_email(text["subject"], text["message"], **_offer(template, customer)), "rewrites": used}
    return {
        "customers": [customer if c["customer_id"] == number else c for c in state["customers"]],
        **_with_draft(state, new, customer, template),
        "rewrite": {},
    }


def after_approve(state: WinBackState) -> str:
    return "rewrite" if state.get("rewrite") else next_step(state)


def next_step(state: WinBackState) -> str:
    """Not a node: after check, approve and send, choose what is next.

    approve while a draft has no decision, then send while a decision has no result, then log.
    With no customers at all it goes straight to log.
    """
    if len(state["decisions"]) < len(state["drafts"]):
        return "approve"
    if len(state["results"]) < len(state["decisions"]):
        return "send"
    return "log"


def after_check(state: WinBackState) -> str:
    return "draft" if needs_redraft(state) else next_step(state)


def send(state: WinBackState, config: RunnableConfig) -> dict:
    """Send one email, or record why not. One per step, so every result is saved before the next."""
    run_id = config["configurable"]["thread_id"]
    done = {r["customer_id"] for r in state["results"]}
    decision = next(d for d in state["decisions"] if d["customer_id"] not in done)
    number = decision["customer_id"]
    customer = next(c for c in state["customers"] if c["customer_id"] == number)
    d = next(d for d in state["drafts"] if d["customer_id"] == number)
    problems = next((p["problems"] for p in state["problems"] if p["customer_id"] == number), [])
    # The place among the approved customers picks the test address, the same on every resume
    approved = [x["customer_id"] for x in state["decisions"] if x["decision"] == "approved"]
    slot = approved.index(number) if number in approved else -1
    result = deliver(run_id, decision, customer, d, problems, slot, template_of(state, customer))
    return {"results": [*state["results"], result]}


SUMMARY_KEYS = ("approved", "rejected", "sent", "dry_run", "refused", "failed", "skipped", "unknown")


def log(state: WinBackState) -> dict:
    """Count what happened. Only numbers, no customer details."""
    counts = Counter(d["decision"] for d in state["decisions"])
    counts.update(r["status"] for r in state["results"] if r["status"] != "rejected")
    summary = {key: counts.get(key, 0) for key in SUMMARY_KEYS}
    logger.info("Win-back run summary: %s", summary)
    return {"summary": summary}
