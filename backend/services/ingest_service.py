import io
import zipfile
from collections import Counter
from pathlib import Path

import pandas as pd
from sqlalchemy import func, insert
from sqlalchemy.orm import Session

from config import BACKEND_DIR, max_upload_bytes
from models import Customer, Order

CUSTOMERS_CSV = BACKEND_DIR / "data" / "customers_enriched.csv"
ORDERS_CSV = BACKEND_DIR / "data" / "orders.csv"
SEED_CUSTOMERS = 2000
SEED_ORDERS = 10000

REQUIRED_CUSTOMER_COLUMNS = [
    "customer_id", "name", "email_addr", "phone", "channel_preference", "segment",
    "total_orders", "total_spent", "days_since_last_order",
]
REQUIRED_ORDER_COLUMNS = [
    "customer_id", "purchase_date", "product_category", "quantity", "total_amount",
]
MAX_INTEGER = 2**31 - 1  # largest value of a MySQL INTEGER column
MAX_EXAMPLES = 20
BATCH = 500


class UploadError(ValueError):
    """The file cannot be used. The message is safe to show to the user."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _read(source, excel: bool = False, nrows: int | None = None) -> pd.DataFrame:
    # Read everything as text: phones keep their "+", and we check numbers ourselves
    options = {"dtype": str, "keep_default_na": False, "na_values": [""], "nrows": nrows}
    if excel:
        return pd.read_excel(source, engine="openpyxl", **options)
    return pd.read_csv(source, encoding="utf-8-sig", **options)


def read_upload(filename: str, content: bytes) -> pd.DataFrame:
    """Check type and size of an uploaded file and read it."""
    limit = max_upload_bytes()
    extension = Path(filename or "").suffix.lower()
    if extension not in (".csv", ".xlsx"):
        raise UploadError("Only .csv and .xlsx files are allowed", 415)
    if len(content) > limit:
        raise UploadError(f"The file is too large (max {limit // (1024 * 1024)} MB)", 413)
    if not content.strip():
        raise UploadError("The file is empty")

    try:
        if extension == ".xlsx":
            # An .xlsx is a zip file: a small one can hide a huge amount of data
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if sum(item.file_size for item in archive.infolist()) > limit * 10:
                    raise UploadError("The Excel file is too large when unpacked", 413)
        elif b"\0" in content:
            raise UploadError("This is not a text CSV file")
        return _read(io.BytesIO(content), excel=extension == ".xlsx")
    except UploadError:
        raise
    except UnicodeDecodeError:
        raise UploadError("The CSV file must be saved as UTF-8")
    except Exception:  # many different parser errors, all mean the same to the user
        raise UploadError(f"The file could not be read as {extension}")


class _Checker:
    """Cleans the columns of a table and remembers why a row was skipped."""

    def __init__(self, df: pd.DataFrame, required: list[str]):
        df = df.rename(columns=lambda name: str(name).strip().lower())
        missing = [column for column in required if column not in df.columns]
        if missing:
            raise UploadError(f"Missing columns: {', '.join(missing)}")
        if not df.columns.is_unique:
            raise UploadError("Two columns have the same name")
        if df.empty:
            raise UploadError("The file has no data rows")
        self.df = df.reset_index(drop=True)
        self.reasons = pd.Series(None, index=self.df.index, dtype=object)
        self.clean = pd.DataFrame(index=self.df.index)

    def _column(self, name: str) -> pd.Series:
        if name not in self.df.columns:
            return pd.Series(None, index=self.df.index, dtype=object)
        text = self.df[name].str.strip()
        return text.mask(text == "")

    def skip(self, rows: pd.Series, reason: str):
        self.reasons[rows & self.reasons.isna()] = reason

    def text(self, name: str, max_length: int, required=False, lower=False):
        value = self._column(name)
        self.skip(value.str.len() > max_length, f"{name} is too long")
        if required:
            self.skip(value.isna(), f"{name} is empty")
        self.clean[name] = value.str.lower() if lower else value

    def number(self, name: str, required=False, integer=False, minimum=None, default=None):
        text = self._column(name)
        value = pd.to_numeric(text, errors="coerce")
        # "not (... <= ...)" is also true for text, NaN and infinity
        bad = text.notna() & ~(value.abs() <= (MAX_INTEGER if integer else 1e15))
        if integer:
            bad |= value.notna() & (value % 1 != 0)
        if minimum is not None:
            bad |= value < minimum
        self.skip(bad, f"{name} is not a valid number")
        if required:
            self.skip(text.isna(), f"{name} is empty")
        self.clean[name] = value if default is None else value.fillna(default)

    def date(self, name: str, required=False):
        text = self._column(name)
        value = pd.to_datetime(text, errors="coerce", format="ISO8601", utc=True)
        self.skip(text.notna() & value.isna(), f"{name} is not a date like 2024-01-31")
        if required:
            self.skip(text.isna(), f"{name} is empty")
        self.clean[name] = value.dt.strftime("%Y-%m-%d %H:%M:%S")

    def rows(self) -> list[tuple[int, dict]]:
        """(index, values) of the good rows. Empty cells become None."""
        good = self.clean[self.reasons.isna()].astype(object)
        good = good.where(good.notna(), None)
        return list(zip(good.index, good.to_dict("records")))

    def report(self, db: Session, added: int, id_column) -> dict:
        skipped = self.reasons.dropna()
        return {
            "status": "success",
            "added": added,
            "skipped": len(skipped),
            "skip_reasons": dict(Counter(skipped)),
            # Row numbers as in Excel (row 1 is the header). No customer data here.
            "skipped_rows": [
                {"row": int(index) + 2, "reason": reason}
                for index, reason in skipped.head(MAX_EXAMPLES).items()
            ],
            "total_in_db": db.query(func.count(id_column)).scalar(),
        }


def _existing_customer_ids(db: Session, ids: set[int]) -> set[int]:
    ids = sorted(ids)
    found = set()
    for start in range(0, len(ids), BATCH):
        query = db.query(Customer.customer_id).filter(Customer.customer_id.in_(ids[start:start + BATCH]))
        found.update(row[0] for row in query)
    return found


def add_customers(db: Session, df: pd.DataFrame) -> dict:
    """Add new customers. Customers that already exist are skipped, not changed."""
    check = _Checker(df, REQUIRED_CUSTOMER_COLUMNS)
    check.number("customer_id", required=True, integer=True, minimum=1)
    check.text("name", 255, required=True)
    check.number("age", integer=True, minimum=0)
    check.text("gender", 20)
    check.text("phone", 32)
    check.text("email_addr", 255)
    check.text("channel_preference", 20, lower=True)
    check.text("segment", 100, lower=True)
    check.number("total_orders", required=True, integer=True, minimum=0)
    check.number("total_spent", required=True)
    check.number("avg_order_value")
    check.text("favorite_category", 100)
    check.date("last_order_date")
    check.number("days_since_last_order", required=True, integer=True)
    check.number("churn", integer=True, minimum=0, default=0)

    rows = check.rows()
    seen = _existing_customer_ids(db, {int(row["customer_id"]) for _, row in rows})
    new = []
    for index, row in rows:
        for column in ("customer_id", "age", "total_orders", "days_since_last_order", "churn"):
            row[column] = None if row[column] is None else int(row[column])
        if row["customer_id"] in seen:
            check.reasons[index] = "customer_id already exists"
            continue
        seen.add(row["customer_id"])
        if row["avg_order_value"] is None:
            orders = row["total_orders"]
            row["avg_order_value"] = round(row["total_spent"] / orders, 2) if orders else 0.0
        new.append(row)

    if new:
        db.execute(insert(Customer), new)
    db.commit()
    return check.report(db, len(new), Customer.customer_id)


def _order_key(row) -> tuple:
    return (
        row["customer_id"], row["purchase_date"], row["product_category"],
        row["quantity"], round(row["total_amount"] or 0, 2),
    )


def _existing_order_keys(db: Session, ids: set[int]) -> set[tuple]:
    ids = sorted(ids)
    columns = (Order.customer_id, Order.purchase_date, Order.product_category, Order.quantity, Order.total_amount)
    keys = set()
    for start in range(0, len(ids), BATCH):
        query = db.query(*columns).filter(Order.customer_id.in_(ids[start:start + BATCH]))
        keys.update(_order_key(row._mapping) for row in query)
    return keys


def add_orders(db: Session, df: pd.DataFrame) -> dict:
    """Add new orders of known customers. The same order twice is added once."""
    check = _Checker(df, REQUIRED_ORDER_COLUMNS)
    check.number("customer_id", required=True, integer=True, minimum=1)
    check.date("purchase_date", required=True)
    check.text("product_category", 100, required=True)
    check.number("product_price")
    check.number("quantity", required=True, integer=True, minimum=1)
    check.number("total_amount", required=True)
    check.text("payment_method", 50)
    check.text("returned", 10, lower=True)

    rows = check.rows()
    ids = {int(row["customer_id"]) for _, row in rows}
    known = _existing_customer_ids(db, ids)
    seen = _existing_order_keys(db, ids & known)
    new = []
    for index, row in rows:
        row["customer_id"] = int(row["customer_id"])
        row["quantity"] = int(row["quantity"])
        row["returned"] = row["returned"] in ("1", "1.0", "true", "yes")
        if row["customer_id"] not in known:
            check.reasons[index] = "customer_id does not exist"
            continue
        key = _order_key(row)
        if key in seen:
            check.reasons[index] = "order already exists"
            continue
        seen.add(key)
        new.append(row)

    if new:
        db.execute(insert(Order), new)
    db.commit()
    return check.report(db, len(new), Order.order_id)


def seed_customers(db: Session) -> dict:
    """Built-in demo data, used by seed.py."""
    return add_customers(db, _read(CUSTOMERS_CSV, nrows=SEED_CUSTOMERS))


def seed_orders(db: Session) -> dict:
    return add_orders(db, _read(ORDERS_CSV, nrows=SEED_ORDERS))
