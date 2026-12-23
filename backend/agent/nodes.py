"""The nodes. A node is a function: it gets the state and returns only the fields it changed."""
import logging
from collections import Counter

import pandas as pd
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from agent.checks import check_email
from agent.drafting import make_email, write_emails
from agent.groups import group_of, risk_levels
from agent.offers import is_expired, offer_for, offer_text
from agent.sending import deliver, recently_emailed
from agent.state import BuyerType, PickedCustomer, WinBackState
from ml.rank_customers import PROCESSED, load_model, rank_customers

logger = logging.getLogger(__name__)

RETAIL_TEST = PROCESSED / "retail_test.csv"
TOP_N = 5
MAX_ATTEMPTS = 2  # the first draft and one redraft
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
    ranked = load_ranked()
    # Not again within 30 days of an email that was sent or maybe sent. Dry runs do not count.
    ranked = ranked.drop(index=list(recently_emailed()), errors="ignore")
    audience = state.get("audience", "all")
    if audience != "all":
        ranked = ranked[ranked["group"] == audience]
    return {"customers": [as_customer(row) for row in ranked.head(TOP_N).itertuples()]}


def _offer(state: WinBackState, customer: PickedCustomer) -> dict:
    """What make_email needs to know: this customer's offer and the last valid day."""
    template = state.get("template")
    return {"offer": offer_for(template, customer.get("group")),
            "valid_until": template["valid_until"] if template else None}


def draft(state: WinBackState) -> dict:
    """Write an email for everyone. The second time, only for the drafts that failed the check."""
    drafts = {d["customer_id"]: d for d in state["drafts"]}
    failed = {p["customer_id"]: p["problems"] for p in state["problems"]}
    todo = [c for c in state["customers"] if c["customer_id"] not in drafts or c["customer_id"] in failed]

    for customer, text in zip(todo, write_emails(todo, failed, state.get("template"))):
        number = customer["customer_id"]
        # The LLM wrote the subject and the message, the code adds the offer
        email = {**text, **make_email(text["subject"], text["message"], **_offer(state, customer))}
        attempts = drafts[number]["attempts"] + 1 if number in drafts else 1
        drafts[number] = {"customer_id": number, **email, "attempts": attempts}
    # What we return replaces the old list, so the good drafts must be in it too
    return {"drafts": list(drafts.values())}


def check(state: WinBackState) -> dict:
    """Test every draft against the rules. No LLM here."""
    customers = {c["customer_id"]: c for c in state["customers"]}
    problems = []
    for d in state["drafts"]:
        found = check_email(d, customers[d["customer_id"]], state.get("template"))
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

    offer = _offer(state, customer)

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
        found = check_email(edited, customer, state.get("template"))
        others = [p for p in state["problems"] if p["customer_id"] != d["customer_id"]]
        return {
            "drafts": [edited if x["customer_id"] == d["customer_id"] else x for x in state["drafts"]],
            "problems": others + ([{"customer_id": d["customer_id"], "problems": found}] if found else []),
        }
    # A draft with problems or an expired offer cannot be approved, and a reject needs a reason: ask again
    return {}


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
    result = deliver(run_id, decision, customer, d, problems, slot, state.get("template"))
    return {"results": [*state["results"], result]}




SUMMARY_KEYS = ("approved", "rejected", "sent", "dry_run", "refused", "failed", "skipped", "unknown")


def log(state: WinBackState) -> dict:
    """Count what happened. Only numbers, no customer details."""
    counts = Counter(d["decision"] for d in state["decisions"])
    counts.update(r["status"] for r in state["results"] if r["status"] != "rejected")
    summary = {key: counts.get(key, 0) for key in SUMMARY_KEYS}
    logger.info("Win-back run summary: %s", summary)
    return {"summary": summary}
