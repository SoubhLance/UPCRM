"""The nodes. A node is a function: it gets the state and returns only the fields it changed."""
import pandas as pd

from agent.state import WinBackState
from ml.rank_customers import PROCESSED, load_model, rank_customers

RETAIL_TEST = PROCESSED / "retail_test.csv"
TOP_N = 5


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
            "buyer_type": "one_time" if row.frequency == 1 else "regular",
        }
        for row in ranked.itertuples()
    ]
    return {"customers": customers}
