"""The win-back agent, for admins only. Every response to an admin says if DRY_RUN is on, errors too.

No route can change DRY_RUN: it is only read from .env.
"""
import logging
from datetime import date, datetime
from typing import Annotated, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from agent import plans, runs
from agent.at_risk import at_risk_customers
from agent.groups import Audience, Group, RunAudience
from agent.nodes import REASON_LENGTH, TOP_N
from agent.sending import test_addresses
from agent.state import BuyerType
from agent.templates import TemplateConflict, TemplateNotFound
from config import dry_run
from dependencies import require_admin
from services.auth_service import User

logger = logging.getLogger(__name__)


class DryRunRoute(APIRoute):
    """Adds dry_run to the error responses. People who are not an admin do not get it."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def handle_with_dry_run(request):
            try:
                return await handle(request)
            except HTTPException as error:
                if error.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
                    raise
                code, detail, headers = error.status_code, error.detail, error.headers
            except RequestValidationError as error:
                code, detail, headers = 422, error.errors(), None
            return JSONResponse(jsonable_encoder({"detail": detail, "dry_run": dry_run()}), code, headers)

        return handle_with_dry_run


router = APIRouter(
    prefix="/agent", tags=["Win-back agent"], dependencies=[Depends(require_admin)], route_class=DryRunRoute
)

Risk = Literal["high", "medium", "low"]


class WithDryRun(BaseModel):
    dry_run: bool = Field(default_factory=dry_run)  # true: no email is really sent


class AtRiskCustomer(BaseModel):
    customer_id: int
    risk: Risk  # compared with the other customers, not a probability
    group: Group  # decides the offer
    days_quiet: int
    orders: int
    buyer_type: BuyerType
    last_email_status: Optional[str] = None
    recently_emailed: bool  # in the last 30 days, so a run cannot be started for them


class AtRiskPage(WithDryRun):
    total: int
    max_chosen: int = TOP_N  # how many customers one run can have
    customers: list[AtRiskCustomer]


class RunBasics(BaseModel):
    run_id: str
    status: Literal["working", "waiting", "stopped", "finished", "cancelled"]
    started_at: datetime  # UTC
    started_by: str  # an admin ID or "terminal"
    cancelled_by: Optional[str] = None
    # All names, if there is more than one template. Empty for runs from before there were templates
    template_name: Optional[str] = None
    open_in_terminal: bool  # true only while the terminal holds the run
    draft_count: int
    decided_count: int
    summary: Optional[dict[str, int]] = None


class RunList(WithDryRun):
    runs: list[RunBasics]


class Place(BaseModel):
    """Counted like JavaScript counts letters. Between start and end is the word."""
    field: Literal["subject", "message"]
    start: int
    end: int


class Issue(BaseModel):
    word: str  # empty if the problem is not about certain words
    text: str  # what is wrong and what to do, for a person
    places: list[Place]


class RunDraft(BaseModel):
    customer_id: int
    group: Optional[Group] = None  # empty for runs from before there were templates
    offer: str  # in words, for example "30% off"
    template_id: Optional[int] = None
    template_name: Optional[str] = None
    valid_until: Optional[date] = None  # the last day of the offer
    offer_expired: bool  # true: it cannot be approved or sent any more
    days_quiet: int
    orders: int
    buyer_type: BuyerType
    subject: str
    message: str
    body: str
    source: str
    problems: list[str]
    issues: list[Issue]  # the same problems, explained for a person
    rewrites_left: int  # how often the AI can write it again
    decision: Optional[str] = None
    reject_reason: Optional[str] = None
    decided_by: Optional[str] = None
    email_status: Optional[str] = None
    email_reason: Optional[str] = None


def _test_address_count() -> int:
    return len(test_addresses())


class RunTemplate(BaseModel):
    name: str
    occasion: str
    valid_until: Optional[date] = None


class RunDetail(RunBasics, WithDryRun):
    # Only the number, never an address. Approved emails after this many are skipped.
    test_address_count: int = Field(default_factory=_test_address_count)
    current_customer_id: Optional[int] = None  # the draft that needs an answer now
    rewriting_customer_id: Optional[int] = None  # the draft that is being written again now
    audience: RunAudience
    templates: list[RunTemplate]
    drafts: list[RunDraft]


class ChosenCustomer(BaseModel):
    customer_id: int
    template_id: int


class NewRun(BaseModel):
    """Either a template and an audience, or the customers with a template for each."""
    model_config = ConfigDict(extra="forbid")

    template_id: Optional[int] = None
    audience: Audience = "all"
    customers: Optional[list[ChosenCustomer]] = None

    @model_validator(mode="after")
    def _one_way(self):
        if (self.customers is None) == (self.template_id is None):
            raise ValueError("Send a template for an audience, or a list of customers, not both")
        if self.customers is not None:
            if self.audience != "all":
                raise ValueError("Chosen customers have no audience")
            if not 1 <= len(self.customers) <= TOP_N:
                raise ValueError(f"Choose from 1 to {TOP_N} customers")
            if len({c.customer_id for c in self.customers}) < len(self.customers):
                raise ValueError("The same customer is in the list more than once")
        return self


class Approve(BaseModel):
    customer_id: int
    action: Literal["approve"]


class Reject(BaseModel):
    customer_id: int
    action: Literal["reject"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=REASON_LENGTH)]


class Edit(BaseModel):
    """What is left out stays as it is."""
    customer_id: int
    action: Literal["edit"]
    subject: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = None
    message: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]] = None

    @model_validator(mode="after")
    def _something_changes(self):
        if self.subject is None and self.message is None:
            raise ValueError("Send a new subject, a new message or both")
        return self


class WriteAgain(BaseModel):
    """The AI writes the draft again, a few times at most. Like the next two it never approves anything."""
    customer_id: int
    action: Literal["write_again"]


class UseStandardText(BaseModel):
    customer_id: int
    action: Literal["standard_text"]


class ChangeTemplate(BaseModel):
    """Another offer and occasion for this customer, and a new draft that fits."""
    customer_id: int
    action: Literal["change_template"]
    template_id: int


Answer = Annotated[
    Union[Approve, Reject, Edit, WriteAgain, UseStandardText, ChangeTemplate], Field(discriminator="action")
]


class TextToCheck(BaseModel):
    customer_id: int
    subject: str = Field(max_length=300)
    message: str = Field(max_length=3000)


class CheckedText(WithDryRun):
    issues: list[Issue]


class PlanCustomer(BaseModel):
    customer_id: int
    group: Group
    days_quiet: int
    orders: int
    offer: str  # in words


class PlanCard(BaseModel):
    """A plan of the copilot, built by code. Nothing starts before an admin starts it."""
    plan_id: str
    expires_at: datetime  # UTC
    template_name: str
    occasion: str
    valid_until: Optional[date] = None
    chat_offer: Optional[str] = None  # typed in the chat, for this run only. Empty: the template's offers
    percent_parts: list[int]  # 25 and 25 if that is how the 50% was typed
    customers: list[PlanCustomer]
    left_out: list[int]  # asked for, but emailed in the last 30 days
    dry_run: bool


class StartedPlan(WithDryRun):
    run_id: Optional[str] = None  # empty if it did not start, then there is a new plan
    changes: list[str]
    new_plan: Optional[PlanCard] = None


def _call(action, *args) -> dict:
    """Run it, and turn its errors into HTTP errors."""
    try:
        return action(*args)
    except (runs.RunNotFound, TemplateNotFound) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error))
    except (runs.RunConflict, TemplateConflict) as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error))
    except runs.BadAnswer as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error))


def no_churn_data(error: Exception) -> HTTPException:
    """No data file, or it does not fit the model."""
    logger.error("The at-risk customers could not be read: %s", type(error).__name__)
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The churn data or model is not ready")


@router.get("/at-risk", response_model=AtRiskPage)
def get_at_risk(
    risk: Optional[Risk] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Customers ranked by the churn model, best to win back first."""
    try:
        total, customers = at_risk_customers(risk, limit, offset)
    except (OSError, ValueError) as error:
        raise no_churn_data(error)
    return {"total": total, "customers": customers}


@router.post("/runs", response_model=RunDetail, status_code=status.HTTP_202_ACCEPTED)
def start_run(body: NewRun, admin: User = Depends(require_admin)):
    """Start a run. The drafts are written in the background: ask for the run until it is "waiting"."""
    if body.customers is None:
        plan = _call(runs.make_plan, body.template_id, body.audience)
    else:
        try:
            plan = _call(runs.make_chosen_plan, {c.customer_id: c.template_id for c in body.customers})
        except (OSError, ValueError) as error:
            raise no_churn_data(error)
    return _call(runs.start_run, runs.admin_id(admin.email), plan)


@router.post("/plans/{plan_id}/start", response_model=StartedPlan)
def start_plan(plan_id: str, admin: User = Depends(require_admin)):
    """Start a plan of the copilot. If something is different now, nothing starts and a new plan comes back."""
    try:
        return _call(plans.start_plan, plan_id, runs.admin_id(admin.email))
    except (OSError, ValueError) as error:
        raise no_churn_data(error)


@router.get("/runs", response_model=RunList)
def list_runs(limit: int = Query(20, ge=1, le=100)):
    return {"runs": runs.list_runs(limit)}


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str):
    return _call(runs.get_run, run_id)


@router.post("/runs/{run_id}/answer", response_model=RunDetail)
def answer_draft(run_id: str, body: Answer, admin: User = Depends(require_admin)):
    """Approve, reject, edit or rewrite the current draft. 409 if customer_id is not the current draft."""
    reply = body.model_dump(exclude={"customer_id"}, exclude_none=True)
    return _call(runs.answer_draft, run_id, body.customer_id, reply, runs.admin_id(admin.email))


@router.post("/runs/{run_id}/check", response_model=CheckedText)
def check_text(run_id: str, body: TextToCheck):
    """What is wrong with a text while someone is still typing it. Nothing is saved."""
    return _call(runs.check_text, run_id, body.customer_id, body.subject, body.message)


@router.post("/runs/{run_id}/continue", response_model=RunDetail, status_code=status.HTTP_202_ACCEPTED)
def continue_run(run_id: str):
    """Go on with a "stopped" run, for example after the server was restarted."""
    return _call(runs.continue_run, run_id)


@router.post("/runs/{run_id}/cancel", response_model=RunDetail)
def cancel_run(run_id: str, admin: User = Depends(require_admin)):
    """End a waiting or stopped run for good. 409 while it is working."""
    return _call(runs.cancel_run, run_id, runs.admin_id(admin.email))
