"""The state: the one dictionary that every node reads from and writes to.

LangGraph can save it at every step, so real names and email addresses must never be in it.
"""
from typing import Literal, TypedDict

BuyerType = Literal["one_time", "occasional", "regular"]  # 1, 2 to 4, 5 or more orders


class PickedCustomer(TypedDict):
    customer_id: int
    days_quiet: int
    orders: int
    buyer_type: BuyerType


class Draft(TypedDict):
    customer_id: int
    subject: str
    body: str  # contains {{first_name}}, never a real name
    source: Literal["llm", "template"]
    provider: str  # "Gemini" or "Groq", empty for the template
    attempts: int  # 1, or 2 after a redraft


class Problem(TypedDict):
    customer_id: int
    problems: list[str]


class WinBackState(TypedDict):
    customers: list[PickedCustomer]  # filled by pick
    drafts: list[Draft]  # filled by draft
    problems: list[Problem]  # filled by check, only for drafts that failed
    decisions: list[dict]  # filled by approve (stage 3)
    results: list[dict]  # filled by send (stage 4)
