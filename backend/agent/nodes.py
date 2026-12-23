"""The nodes. A node is a function: it gets the state and returns only the fields it changed."""
import logging
from collections import Counter

import pandas as pd
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from agent.checks import check_draft
from agent.drafting import make_email, write_emails
from agent.sending import deliver, recently_emailed
from agent.state import BuyerType, Draft, PickedCustomer, WinBackState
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


def load_ranked(leave_out=(), top_n: int | None = None) -> pd.DataFrame:
    """The customers ranked by the saved churn model, best first."""
    table = pd.read_csv(RETAIL_TEST, index_col="customer_id")
    table = table.drop(index=list(leave_out), errors="ignore")
    model, features = load_model()
    return rank_customers(table, model, features, top_n=top_n)


def as_customer(row) -> PickedCustomer:
    """One row of load_ranked().itertuples(), without spend and score.

    int() turns numpy numbers into plain Python ones, which are safe to save.
    """
    return {
        "customer_id": int(row.Index),
        "days_quiet": int(row.recency_days),
        "orders": int(row.frequency),
        "buyer_type": buyer_type(int(row.frequency)),
    }


def pick(state: WinBackState) -> dict:
    """Choose the best customers to win back, using the saved churn model."""
    # Not again within 30 days of an email that was sent or maybe sent. Dry runs do not count.
    ranked = load_ranked(leave_out=recently_emailed(), top_n=TOP_N)
    return {"customers": [as_customer(row) for row in ranked.itertuples()]}


def draft(state: WinBackState) -> dict:
    """Write an email for everyone. The second time, only for the drafts that failed the check."""
    drafts = {d["customer_id"]: d for d in state["drafts"]}
    failed = {p["customer_id"]: p["problems"] for p in state["problems"]}
    todo = [c for c in state["customers"] if c["customer_id"] not in drafts or c["customer_id"] in failed]

    for customer, email in zip(todo, write_emails(todo, failed)):
        number = customer["customer_id"]
        attempts = drafts[number]["attempts"] + 1 if number in drafts else 1
        drafts[number] = {"customer_id": number, **email, "attempts": attempts}
    # What we return replaces the old list, so the good drafts must be in it too
    return {"drafts": list(drafts.values())}


def check(state: WinBackState) -> dict:
    """Test every draft against the rules. No LLM here."""
    customers = {c["customer_id"]: c for c in state["customers"]}
    problems = []
    for d in state["drafts"]:
        found = _check(d, customers[d["customer_id"]])
        if found:
            problems.append({"customer_id": d["customer_id"], "problems": found})
    return {"problems": problems}


def _check(d: Draft, customer: PickedCustomer) -> list[str]:
    return check_draft(d["subject"], d["message"], customer["buyer_type"], customer["days_quiet"], body=d["body"])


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

    answer = interrupt({
        "customer_id": d["customer_id"], "buyer_type": customer["buyer_type"], "orders": customer["orders"],
        "days_quiet": customer["days_quiet"], "subject": d["subject"], "message": d["message"],
        "body": d["body"], "problems": problems,
    })

    action = answer.get("action")
    decided_by = answer.get("decided_by", "terminal")  # the API adds the admin ID
    if action == "approve" and not problems:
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
        email = make_email(answer.get("subject", d["subject"]).strip(), answer.get("message", d["message"]).strip())
        edited = {**d, **email, "source": "edited"}
        found = _check(edited, customer)
        others = [p for p in state["problems"] if p["customer_id"] != d["customer_id"]]
        return {
            "drafts": [edited if x["customer_id"] == d["customer_id"] else x for x in state["drafts"]],
            "problems": others + ([{"customer_id": d["customer_id"], "problems": found}] if found else []),
        }
    # A draft with problems cannot be approved, and a reject needs a reason: ask again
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
    result = deliver(run_id, decision, customer, d, problems, slot)
    return {"results": [*state["results"], result]}




SUMMARY_KEYS = ("approved", "rejected", "sent", "dry_run", "refused", "failed", "skipped", "unknown")


def log(state: WinBackState) -> dict:
    """Count what happened. Only numbers, no customer details."""
    counts = Counter(d["decision"] for d in state["decisions"])
    counts.update(r["status"] for r in state["results"] if r["status"] != "rejected")
    summary = {key: counts.get(key, 0) for key in SUMMARY_KEYS}
    logger.info("Win-back run summary: %s", summary)
    return {"summary": summary}
