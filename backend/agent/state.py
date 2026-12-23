"""The state: the one dictionary that every node reads from and writes to.

LangGraph can save it at every step, so real names and email addresses must never be in it.
"""
from typing import Literal, TypedDict


class PickedCustomer(TypedDict):
    customer_id: int
    days_quiet: int
    orders: int
    buyer_type: Literal["one_time", "regular"]


class WinBackState(TypedDict):
    customers: list[PickedCustomer]  # filled by pick
    drafts: list[dict]  # filled by draft (stage 2)
    problems: list[dict]  # filled by check (stage 2)
    decisions: list[dict]  # filled by approve (stage 3)
    results: list[dict]  # filled by send (stage 4)
