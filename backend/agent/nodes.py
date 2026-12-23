"""The nodes. A node is a function: it gets the state and returns only the fields it changed."""
import pandas as pd
from langgraph.types import interrupt

from agent.checks import check_draft
from agent.drafting import make_email, write_emails
from agent.state import BuyerType, Draft, PickedCustomer, WinBackState
from ml.rank_customers import PROCESSED, load_model, rank_customers

RETAIL_TEST = PROCESSED / "retail_test.csv"
TOP_N = 5
MAX_ATTEMPTS = 2  # the first draft and one redraft
REASON_LENGTH = 200  # a reject reason is short


def buyer_type(orders: int) -> BuyerType:
    if orders == 1:
        return "one_time"
    return "occasional" if orders <= 4 else "regular"


def pick(state: WinBackState) -> dict:
    """Choose the best customers to win back, using the saved churn model."""
    table = pd.read_csv(RETAIL_TEST, index_col="customer_id")
    model, features = load_model()
    ranked = rank_customers(table, model, features, top_n=TOP_N)

    # int() turns numpy numbers into plain Python ones, which are safe to save.
    # Spend and scores are left out: the later steps do not need them.
    customers = [
        {
            "customer_id": int(row.Index),
            "days_quiet": int(row.recency_days),
            "orders": int(row.frequency),
            "buyer_type": buyer_type(int(row.frequency)),
        }
        for row in ranked.itertuples()
    ]
    return {"customers": customers}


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
    if action == "approve" and not problems:
        decision = {"customer_id": d["customer_id"], "decision": "approved", "reason": ""}
        return {"decisions": [*state["decisions"], decision]}
    if action == "reject":
        reason = " ".join(str(answer.get("reason", "")).split())[:REASON_LENGTH]
        if reason:
            decision = {"customer_id": d["customer_id"], "decision": "rejected", "reason": reason}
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


def all_decided(state: WinBackState) -> bool:
    """Not a node: after approve, stop when every draft has a decision, else ask about the next one."""
    return len(state["decisions"]) == len(state["drafts"])
