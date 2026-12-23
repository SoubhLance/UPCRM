"""The nodes. A node is a function: it gets the state and returns only the fields it changed."""
import pandas as pd

from agent.checks import check_draft
from agent.drafting import write_emails
from agent.state import BuyerType, WinBackState
from ml.rank_customers import PROCESSED, load_model, rank_customers

RETAIL_TEST = PROCESSED / "retail_test.csv"
TOP_N = 5
MAX_ATTEMPTS = 2  # the first draft and one redraft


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
        customer = customers[d["customer_id"]]
        found = check_draft(d["subject"], d["body"], customer["buyer_type"], customer["days_quiet"])
        if found:
            problems.append({"customer_id": d["customer_id"], "problems": found})
    return {"problems": problems}


def needs_redraft(state: WinBackState) -> bool:
    """Not a node: the graph asks this after check, to choose where to go next."""
    failed = {p["customer_id"] for p in state["problems"]}
    return any(d["customer_id"] in failed and d["attempts"] < MAX_ATTEMPTS for d in state["drafts"])
