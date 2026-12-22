from typing import Optional

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import Customer

# The one definition of "inactive": more than 90 days since the last order.
INACTIVE_AFTER_DAYS = 90


def is_inactive():
    return Customer.days_since_last_order > INACTIVE_AFTER_DAYS


# Segments calculated from customer data
RULE_SEGMENTS = {
    "inactive_customers": is_inactive,
    "vip_customers": lambda: Customer.total_spent > 10000,
    "frequent_buyers": lambda: Customer.total_orders > 20,
    "electronics_lovers": lambda: Customer.favorite_category == "Electronics",
    "high_value_customers": lambda: Customer.total_spent > 5000,
}

# Labels of the built-in data. Labels from uploaded files are found in the database.
KNOWN_LABELS = {"at_risk", "churned", "high_spender", "loyal", "new", "regular"}


class UnknownSegmentError(ValueError):
    pass


class EmptyAudienceError(ValueError):
    pass


def segment_filter(db: Session, segment: str):
    """Turn a segment name into a database condition.

    An unknown name raises an error. It must never mean "all customers".
    """
    name = segment.strip().lower()
    if name in RULE_SEGMENTS:
        return RULE_SEGMENTS[name]()

    has_label = func.lower(Customer.segment) == name
    if name in KNOWN_LABELS:
        return has_label
    if name and db.query(Customer.customer_id).filter(has_label).first():
        return has_label

    known = ", ".join(sorted(RULE_SEGMENTS) + sorted(KNOWN_LABELS))
    raise UnknownSegmentError(f"Unknown segment. Use one of: {known}, or a segment from your data.")


class AudienceFilters(BaseModel):
    """Filters the copilot may use. An unknown filter is an error, because
    ignoring it would quietly target more people."""

    model_config = ConfigDict(extra="forbid")

    days_inactive_min: Optional[int] = None  # more than this many days
    days_inactive_max: Optional[int] = None
    segment: Optional[str] = None
    channel_preference: Optional[str] = None
    min_total_spent: Optional[float] = None
    max_total_spent: Optional[float] = None
    favorite_category: Optional[str] = None
    churn: Optional[int] = None

    def is_empty(self) -> bool:
        return not self.model_dump(exclude_none=True)


def apply_filters(db: Session, query, filters: AudienceFilters):
    if filters.days_inactive_min is not None:
        query = query.filter(Customer.days_since_last_order > filters.days_inactive_min)
    if filters.days_inactive_max is not None:
        query = query.filter(Customer.days_since_last_order <= filters.days_inactive_max)
    if filters.segment is not None:
        query = query.filter(segment_filter(db, filters.segment))
    if filters.channel_preference is not None:
        query = query.filter(func.lower(Customer.channel_preference) == filters.channel_preference.lower())
    if filters.min_total_spent is not None:
        query = query.filter(Customer.total_spent >= filters.min_total_spent)
    if filters.max_total_spent is not None:
        query = query.filter(Customer.total_spent <= filters.max_total_spent)
    if filters.favorite_category is not None:
        query = query.filter(func.lower(Customer.favorite_category) == filters.favorite_category.lower())
    if filters.churn is not None:
        query = query.filter(Customer.churn == filters.churn)
    return query
