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
from pydantic import BaseModel, Field, StringConstraints, model_validator

from agent import runs
from agent.at_risk import at_risk_customers
from agent.groups import Audience, Group
from agent.nodes import REASON_LENGTH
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


class AtRiskPage(WithDryRun):
    total: int
    customers: list[AtRiskCustomer]


class RunBasics(BaseModel):
    run_id: str
    status: Literal["working", "waiting", "stopped", "finished", "cancelled"]
    started_at: datetime  # UTC
    started_by: str  # an admin ID or "terminal"
    cancelled_by: Optional[str] = None
    template_name: Optional[str] = None  # empty for runs from before there were templates
    open_in_terminal: bool  # true only while the terminal holds the run
    draft_count: int
    decided_count: int
    summary: Optional[dict[str, int]] = None


class RunList(WithDryRun):
    runs: list[RunBasics]


class RunDraft(BaseModel):
    customer_id: int
    group: Optional[Group] = None  # empty for runs from before there were templates
    offer: str  # in words, for example "30% off"
    days_quiet: int
    orders: int
    buyer_type: BuyerType
    subject: str
    message: str
    body: str
    source: str
    problems: list[str]
    decision: Optional[str] = None
    reject_reason: Optional[str] = None
    decided_by: Optional[str] = None
    email_status: Optional[str] = None
    email_reason: Optional[str] = None


def _test_address_count() -> int:
    return len(test_addresses())


class RunDetail(RunBasics, WithDryRun):
    # Only the number, never an address. Approved emails after this many are skipped.
    test_address_count: int = Field(default_factory=_test_address_count)
    current_customer_id: Optional[int] = None  # the draft that needs an answer now
    occasion: Optional[str] = None
    audience: Audience
    valid_until: Optional[date] = None  # the last day of the offer
    offer_expired: bool  # true: nothing can be approved or sent any more
    drafts: list[RunDraft]


class NewRun(BaseModel):
    template_id: int
    audience: Audience = "all"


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


Answer = Annotated[Union[Approve, Reject, Edit], Field(discriminator="action")]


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


@router.get("/at-risk", response_model=AtRiskPage)
def get_at_risk(
    risk: Optional[Risk] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Customers ranked by the churn model, best to win back first."""
    try:
        total, customers = at_risk_customers(risk, limit, offset)
    except (OSError, ValueError) as error:  # no data file, or it does not fit the model
        logger.error("At-risk list failed: %s", type(error).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The churn data or model is not ready")
    return {"total": total, "customers": customers}


@router.post("/runs", response_model=RunDetail, status_code=status.HTTP_202_ACCEPTED)
def start_run(body: NewRun, admin: User = Depends(require_admin)):
    """Start a run. The drafts are written in the background: ask for the run until it is "waiting"."""
    return _call(runs.start_run, runs.admin_id(admin.email), body.template_id, body.audience)


@router.get("/runs", response_model=RunList)
def list_runs(limit: int = Query(20, ge=1, le=100)):
    return {"runs": runs.list_runs(limit)}


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str):
    return _call(runs.get_run, run_id)


@router.post("/runs/{run_id}/answer", response_model=RunDetail)
def answer_draft(run_id: str, body: Answer, admin: User = Depends(require_admin)):
    """Approve, reject or edit the current draft. 409 if customer_id is not the current draft."""
    reply = body.model_dump(exclude={"customer_id"}, exclude_none=True)
    return _call(runs.answer_draft, run_id, body.customer_id, reply, runs.admin_id(admin.email))


@router.post("/runs/{run_id}/continue", response_model=RunDetail, status_code=status.HTTP_202_ACCEPTED)
def continue_run(run_id: str):
    """Go on with a "stopped" run, for example after the server was restarted."""
    return _call(runs.continue_run, run_id)


@router.post("/runs/{run_id}/cancel", response_model=RunDetail)
def cancel_run(run_id: str, admin: User = Depends(require_admin)):
    """End a waiting or stopped run for good. 409 while it is working."""
    return _call(runs.cancel_run, run_id, runs.admin_id(admin.email))
