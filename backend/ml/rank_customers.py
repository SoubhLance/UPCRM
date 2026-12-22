"""
Rank customers for win-back emails with the trained churn model (no training here).

priority = churn_score * log1p(net_spend)

Run from any folder:  python backend/ml/rank_customers.py
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

# Built from this file's location, so the script works from any folder
BACKEND = Path(__file__).resolve().parents[1]
ARTIFACTS = BACKEND / "ml" / "artifacts"
PROCESSED = BACKEND / "data" / "processed"

COLUMNS = ["churn_score", "net_spend", "recency_days", "frequency", "priority"]


def load_model():
    model = xgb.XGBClassifier()
    model.load_model(ARTIFACTS / "xgboost.json")
    # Use the saved list, so the columns have the same names and order as in training
    features = json.loads((ARTIFACTS / "metadata.json").read_text())["features"]
    return model, features


def check_features(df, features):
    """Stop if the model was trained on different columns than the data has."""
    columns = set(df.columns) - {"churn"}  # churn is the answer, not a feature
    missing, new = sorted(set(features) - columns), sorted(columns - set(features))
    if missing or new:
        raise ValueError(
            "The saved model does not match the data, so its scores would be wrong.\n"
            f"  model needs, data does not have: {missing}\n"
            f"  data has, model does not know:   {new}\n"
            "Retrain first: run ml/churn_training.ipynb, then run this script again."
        )


def rank_customers(df, model, features, top_n=10):
    """Return the top_n customers, best first. top_n=None returns everyone.

    Customers with net_spend 0 are left out: they returned everything they bought.
    """
    check_features(df, features)
    # "!= 0" keeps missing values, so the check below catches them
    df = df[df["net_spend"] != 0]
    ranked = df.copy()  # do not change the caller's table
    # Only the listed features go in, so the churn answer can never reach the model
    ranked["churn_score"] = model.predict_proba(df[features])[:, 1].astype(float)
    # All spend up to today, not recent spend: customers who went quiet have recent spend 0,
    # and they are the ones we want back. log1p stops a few huge spenders from winning.
    ranked["priority"] = ranked["churn_score"] * np.log1p(ranked["net_spend"])

    # A 0 or missing priority would hide a customer at the bottom, so stop instead
    if not (ranked["priority"] > 0).all():
        raise ValueError("some customers have a zero, negative or missing priority")

    # A stable sort keeps ties in the same order on every run
    ranked = ranked.sort_values("priority", ascending=False, kind="stable")[COLUMNS]
    return ranked if top_n is None else ranked.head(top_n)


def main():
    customers = pd.read_csv(PROCESSED / "retail_test.csv", index_col="customer_id")
    model, features = load_model()
    try:
        ranked = rank_customers(customers, model, features, top_n=None)
    except ValueError as error:
        sys.exit(f"STOPPED: {error}")  # a clear message instead of a long traceback
    print(f"left out {len(customers) - len(ranked):,} customers with net_spend 0")

    # Two other ways to sort the same customers, to see what log1p and spend change
    no_log = ranked["churn_score"] * ranked["net_spend"]
    views = {
        "churn_score * log1p(net_spend)  <- the one we use": ranked,
        "churn_score alone": ranked.sort_values(
            "churn_score", ascending=False, kind="stable"
        ),
        "churn_score * net_spend, no log": ranked.loc[
            no_log.sort_values(ascending=False, kind="stable").index
        ],
    }
    for title, table in views.items():
        print(f"\nTop 10 by {title}")
        print(
            table.head(10)
            .round({"churn_score": 3, "net_spend": 2, "priority": 3})
            .to_string()
        )

    out = PROCESSED / "ranked_customers.csv"
    ranked.to_csv(out)
    print(f"\nsaved {len(ranked):,} customers to {out}")


if __name__ == "__main__":
    main()
