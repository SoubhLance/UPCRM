"""The state: the one dictionary that every node reads from and writes to.

LangGraph can save it at every step, so real names and email addresses must never be in it.
"""
from typing import Literal, NotRequired, TypedDict

from agent.groups import Audience, Group

BuyerType = Literal["one_time", "occasional", "regular"]  # 1, 2 to 4, 5 or more orders


class PickedCustomer(TypedDict):
    customer_id: int
    days_quiet: int
    orders: int
    buyer_type: BuyerType
    group: NotRequired[Group]  # decides the offer. Runs from before templates do not have it


class TemplateCopy(TypedDict):
    """The template as it was when the run started. Later edits do not change it."""
    template_id: int
    name: str
    occasion: str  # for the LLM
    theme_note: str  # for the LLM
    offers: dict[Group, dict]  # one offer per group, see agent.offers. Never for the LLM
    valid_until: str | None  # a day like "2026-12-25"


class Draft(TypedDict):
    customer_id: int
    subject: str
    message: str  # the 2 or 3 sentences the LLM (or a person) wrote
    body: str  # the whole email, built by code from the message. Has {{first_name}}, never a real name
    source: Literal["llm", "template", "edited"]
    provider: str  # "Gemini" or "Groq", empty for the template
    attempts: int  # 1, or 2 after a redraft


class Problem(TypedDict):
    customer_id: int
    problems: list[str]


class Decision(TypedDict):
    customer_id: int
    decision: Literal["approved", "rejected"]
    reason: str  # why it was rejected, empty when approved
    decided_by: str  # an admin ID, never an email address, or "terminal"


class SendResult(TypedDict):
    customer_id: int
    # sent, dry_run, refused, failed, skipped, unknown or cancelled. A rejected draft is "rejected".
    status: str
    reason: str  # short, never an address or a name


class WinBackState(TypedDict):
    # Set at the start. Runs from before templates do not have these two, see offers.OLD_OFFER
    template: NotRequired[TemplateCopy | None]
    audience: NotRequired[Audience]
    customers: list[PickedCustomer]  # filled by pick
    drafts: list[Draft]  # filled by draft
    problems: list[Problem]  # filled by check, only for drafts that failed
    decisions: list[Decision]  # filled by approve, one per draft
    results: list[SendResult]  # filled by send, one per decision
    summary: dict[str, int]  # filled by log
