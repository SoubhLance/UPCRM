"""Sending the approved emails, and the agent_emails table that makes sure none goes out twice.

Addresses and names live only inside deliver(). They are never put in the state, the
table, the logs or the terminal.
"""
import logging
from datetime import datetime, timedelta, timezone

from agent.checks import check_draft
from agent.drafting import PLACEHOLDER
from agent.state import Decision, Draft, PickedCustomer, SendResult
from config import env_list
from database import SessionLocal, engine
from models import AgentEmail
from services.email_service import send_email

logger = logging.getLogger(__name__)

SUBJECT_PREFIX = "[TEST] "
QUIET_DAYS = 30  # pick skips anyone emailed in this many days
COUNTS_AS_EMAILED = ("sent", "unknown")  # a dry run does not count
# Made-up first names for the test addresses. Real names are never used.
FIRST_NAMES = ["Avery", "Rowan", "Quinn", "Sasha", "Jules", "Remy", "Noor", "Kit", "Lior", "Tamsin"]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _session():
    AgentEmail.__table__.create(bind=engine, checkfirst=True)
    return SessionLocal()


def test_addresses() -> list[str]:
    """TEST_EMAILS in the order written in .env. config.test_emails() is a set, so its order can change."""
    addresses = []
    for address in env_list("TEST_EMAILS"):
        if address.lower() not in addresses:
            addresses.append(address.lower())
    return addresses


def recently_emailed(days: int = QUIET_DAYS) -> set[int]:
    """Customers with an email sent, or maybe sent, in the last days."""
    with _session() as db:
        rows = db.query(AgentEmail.customer_id).filter(
            AgentEmail.status.in_(COUNTS_AS_EMAILED), AgentEmail.time >= _now() - timedelta(days=days)
        )
        return {row.customer_id for row in rows}


def _save(run_id: str, customer: PickedCustomer, decision: str, status: str, reason: str) -> None:
    """Insert or update the row for this run and customer."""
    with _session() as db:
        row = db.query(AgentEmail).filter_by(run_id=run_id, customer_id=customer["customer_id"]).one_or_none()
        if row is None:
            row = AgentEmail(run_id=run_id, customer_id=customer["customer_id"], buyer_type=customer["buyer_type"])
            db.add(row)
        row.decision, row.status, row.reason, row.time = decision, status, reason[:200], _now()
        db.commit()


def saved_status(run_id: str, customer_id: int) -> tuple[str, str] | None:
    with _session() as db:
        row = db.query(AgentEmail).filter_by(run_id=run_id, customer_id=customer_id).one_or_none()
        return (row.status, row.reason) if row else None


def deliver(run_id: str, decision: Decision, customer: PickedCustomer, draft: Draft,
            problems: list[str], slot: int) -> SendResult:
    """Send one email, or say why not. slot is this customer's place among the approved ones."""
    number = customer["customer_id"]

    def result(status: str, reason: str = "") -> SendResult:
        return {"customer_id": number, "status": status, "reason": reason}

    # A row from before means this step already ran, then the run stopped
    saved = saved_status(run_id, number)
    if saved:
        status, reason = saved
        if status == "sending":
            reason = "the run stopped while sending, check the test mailbox"
            _save(run_id, customer, decision["decision"], "unknown", reason)
            logger.warning("Customer %s: status unknown, not sent again", number)
            return result("unknown", reason)
        return result(status, reason)  # finished before, never send again

    if decision["decision"] != "approved":
        _save(run_id, customer, decision["decision"], "rejected", "rejected by the reviewer")
        return result("rejected", "rejected by the reviewer")

    # Check again right before sending
    found = problems or check_draft(draft["subject"], draft["message"], customer["buyer_type"],
                                    customer["days_quiet"], body=draft["body"])
    if found:
        _save(run_id, customer, "approved", "skipped", "the draft has problems")
        return result("skipped", "the draft has problems")

    addresses = test_addresses()
    if slot >= len(addresses):
        _save(run_id, customer, "approved", "skipped", "no test address left")
        return result("skipped", "no test address left")
    address, name = addresses[slot], FIRST_NAMES[slot % len(FIRST_NAMES)]

    subject = SUBJECT_PREFIX + draft["subject"].replace(PLACEHOLDER, name)
    body = draft["body"].replace(PLACEHOLDER, name)
    if "{{" in subject or "{{" in body:
        _save(run_id, customer, "approved", "failed", "a placeholder is left")
        return result("failed", "a placeholder is left")

    # Saved before the email goes out. If the run stops after this, it is never sent again.
    _save(run_id, customer, "approved", "sending", "")
    status, reason = send_email(address, subject, body, with_reason=True)
    _save(run_id, customer, "approved", status, reason)
    return result(status, reason)
