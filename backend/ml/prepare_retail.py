"""
Build churn datasets from UCI Online Retail II.

Churn definition: a customer active in the 365 days before a cutoff date is
churned (1) if they make no purchase in the 90 days after the cutoff.

Two snapshots, split by time (no leakage from the future):
  train: cutoff = last_date - 180d, labels from the next 90d
  test : cutoff = last_date - 90d,  labels from the last 90d

net_spend = purchases minus cancellations (invoices starting with "C") up to the
cutoff, never below 0. All other features use purchases only.

Outputs (data/processed/):
  retail_{train,test}.csv      one row per customer, tabular features + churn
  retail_seq_{train,test}.npz  X: (n, 52, 3) weekly [spend, invoices, items], y, ids

Run from backend/:  python ml/prepare_retail.py
"""
from pathlib import Path
import numpy as np
import pandas as pd

RAW = Path("data/raw/online_retail_II.xlsx")
CACHE = Path("data/raw/online_retail_II_clean.csv")
CANCEL_CACHE = Path("data/raw/online_retail_II_cancellations.csv")
OUT = Path("data/processed")
LABEL_DAYS = 90
ACTIVE_DAYS = 365
SEQ_WEEKS = 52


def build_caches():
    print("reading xlsx (slow, 1-3 min, only the first time)...")
    sheets = pd.read_excel(RAW, sheet_name=None, engine="openpyxl")
    df = pd.concat(sheets.values(), ignore_index=True)
    n0 = len(df)
    df = df.dropna(subset=["Customer ID"])
    cancelled = df["Invoice"].astype(str).str.startswith("C")
    # cancellations have a negative quantity, purchases a positive one
    for path, part in (
        (CACHE, df[~cancelled & (df["Quantity"] > 0) & (df["Price"] > 0)]),
        (CANCEL_CACHE, df[cancelled & (df["Quantity"] < 0) & (df["Price"] > 0)]),
    ):
        if path.exists():
            continue  # keep a cache that is already there
        part = part.drop_duplicates()
        part["Customer ID"] = part["Customer ID"].astype(int)
        part["Amount"] = part["Quantity"] * part["Price"]
        part = part[["Invoice", "StockCode", "Quantity", "InvoiceDate", "Price",
                     "Customer ID", "Country", "Amount"]]
        part.to_csv(path, index=False)
        print(f"kept {len(part):,} of {n0:,} rows, cached to {path}")


def load_clean() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (purchases, cancellations)."""
    if not (CACHE.exists() and CANCEL_CACHE.exists()):
        build_caches()
    df = pd.read_csv(CACHE, parse_dates=["InvoiceDate"])
    cancels = pd.read_csv(CANCEL_CACHE, parse_dates=["InvoiceDate"])
    print(f"loaded cache: {len(df):,} purchase rows, {len(cancels):,} cancellation rows")
    return df, cancels


def snapshot(df: pd.DataFrame, cancels: pd.DataFrame, cutoff: pd.Timestamp):
    past = df[df["InvoiceDate"] <= cutoff]
    # a refund made after the cutoff is not known yet, so using it would be leakage
    past_cancels = cancels[cancels["InvoiceDate"] <= cutoff]
    future = df[(df["InvoiceDate"] > cutoff) &
                (df["InvoiceDate"] <= cutoff + pd.Timedelta(days=LABEL_DAYS))]

    last = past.groupby("Customer ID")["InvoiceDate"].max()
    active = last[last > cutoff - pd.Timedelta(days=ACTIVE_DAYS)].index
    past = past[past["Customer ID"].isin(active)]

    inv = (past.groupby(["Customer ID", "Invoice"])
           .agg(date=("InvoiceDate", "max"), spend=("Amount", "sum"),
                items=("Quantity", "sum")).reset_index())

    g = inv.groupby("Customer ID")
    bought = g["spend"].sum()
    # cancellation amounts are negative, so adding them subtracts the refunds
    refunds = past_cancels.groupby("Customer ID")["Amount"].sum()
    net = bought + refunds.reindex(bought.index, fill_value=0)
    feat = pd.DataFrame({
        "recency_days": (cutoff - g["date"].max()).dt.days,
        "tenure_days": (cutoff - g["date"].min()).dt.days,
        "frequency": g.size(),
        # never below 0; rounded to pennies so a full refund gives exactly 0
        "net_spend": net.clip(lower=0).round(2),
        "avg_basket": g["spend"].mean(),
        "avg_items": g["items"].mean(),
    })
    for d in (30, 90, 180):
        recent = inv[inv["date"] > cutoff - pd.Timedelta(days=d)]
        feat[f"invoices_{d}d"] = recent.groupby("Customer ID").size()
        feat[f"spend_{d}d"] = recent.groupby("Customer ID")["spend"].sum()
    feat = feat.fillna(0)
    feat["n_products"] = past.groupby("Customer ID")["StockCode"].nunique()
    gaps = inv.sort_values("date").groupby("Customer ID")["date"].diff().dt.days
    feat["avg_gap_days"] = gaps.groupby(inv["Customer ID"]).mean().fillna(-1)
    feat["is_uk"] = (past.groupby("Customer ID")["Country"].agg(
        lambda s: s.mode()[0]) == "United Kingdom").astype(int)

    buyers = set(future["Customer ID"].unique())
    feat["churn"] = [0 if c in buyers else 1 for c in feat.index]
    feat.index.name = "customer_id"

    # weekly sequences, oldest -> newest, last week ends at cutoff
    week = ((cutoff - inv["date"]).dt.days // 7)
    inv = inv[week < SEQ_WEEKS].assign(w=SEQ_WEEKS - 1 - week[week < SEQ_WEEKS])
    ids = feat.index.to_numpy()
    pos = {c: i for i, c in enumerate(ids)}
    X = np.zeros((len(ids), SEQ_WEEKS, 3), dtype=np.float32)
    wk = inv.groupby(["Customer ID", "w"]).agg(
        spend=("spend", "sum"), n=("Invoice", "count"), items=("items", "sum"))
    for (c, w), r in wk.iterrows():
        X[pos[c], int(w)] = (r["spend"], r["n"], r["items"])
    return feat, X, feat["churn"].to_numpy(), ids


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df, cancels = load_clean()
    end = df["InvoiceDate"].max().normalize()
    print(f"data range: {df['InvoiceDate'].min().date()} to {end.date()}")
    for name, days_back in (("train", 2 * LABEL_DAYS), ("test", LABEL_DAYS)):
        cutoff = end - pd.Timedelta(days=days_back)
        feat, X, y, ids = snapshot(df, cancels, cutoff)
        feat.to_csv(OUT / f"retail_{name}.csv")
        np.savez_compressed(OUT / f"retail_seq_{name}.npz", X=X, y=y, ids=ids)
        print(f"{name}: cutoff {cutoff.date()}, {len(feat):,} customers, "
              f"churn rate {y.mean():.1%}, seq {X.shape}")


if __name__ == "__main__":
    main()
