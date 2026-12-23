"""Sending the approved emails, and the agent_emails table that makes sure none goes out twice.

Addresses and names live only inside deliver(). They are never put in the state, the
table, the logs or the terminal.
"""
import logging
from datetime import datetime, timedelta, timezone

from agent.checks import check_email
from agent.drafting import PLACEHOLDER
from agent.offers import is_expired
from agent.state import Decision, Draft, PickedCustomer, SendResult, TemplateCopy, WinBackState
from agent.tables import prepare_tables
from config import env_list
from database import SessionLocal
from models import AgentEmail
from services.email_service import send_email

logger = logging.getLogger(__name__)

SUBJECT_PREFIX = "[TEST] "
QUIET_DAYS = 30  # pick skips anyone emailed in this many days
COUNTS_AS_EMAILED = ("sent", "unknown")  # a dry run does not count
STOPPED_WHILE_SENDING = "the run stopped while sending, check the test mailbox"
# Made-up first names for the test addresses. Real names are never used.
FIRST_NAMES = ["Avery", "Rowan", "Quinn", "Sasha", "Jules", "Remy", "Noor", "Kit", "Lior", "Tamsin"]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _session():
    prepare_tables()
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


def emailed_in_another_run(run_id: str, customer_id: int, days: int = QUIET_DAYS) -> bool:
    """Checked right before sending. "sending" counts too: that email may have gone out."""
    with _session() as db:
        return db.query(AgentEmail.id).filter(
            AgentEmail.customer_id == customer_id, AgentEmail.run_id != run_id,
            AgentEmail.status.in_((*COUNTS_AS_EMAILED, "sending")), AgentEmail.time >= _now() - timedelta(days=days),
        ).first() is not None


def _save(run_id: str, customer: PickedCustomer, decision: str, status: str, reason: str,
          decided_by: str = "") -> None:
    """Insert or update the row for this run and customer."""
    with _session() as db:
        row = db.query(AgentEmail).filter_by(run_id=run_id, customer_id=customer["customer_id"]).one_or_none()
        if row is None:
            row = AgentEmail(run_id=run_id, customer_id=customer["customer_id"], buyer_type=customer["buyer_type"])
            db.add(row)
        row.decision, row.status, row.reason, row.time = decision, status, reason[:200], _now()
        row.decided_by = decided_by
        db.commit()


def saved_status(run_id: str, customer_id: int) -> tuple[str, str] | None:
    with _session() as db:
        row = db.query(AgentEmail).filter_by(run_id=run_id, customer_id=customer_id).one_or_none()
        return (row.status, row.reason) if row else None


def saved_results(run_id: str) -> list[SendResult]:
    """What the log says about every customer of one run."""
    with _session() as db:
        rows = db.query(AgentEmail).filter_by(run_id=run_id).order_by(AgentEmail.id)
        return [{"customer_id": r.customer_id, "status": r.status, "reason": r.reason} for r in rows]


def close_log(run_id: str, state: WinBackState) -> None:
    """For a cancelled run: log the decisions that were never carried out.

    Rows of emails that were already handled stay as they are. After this every decision has
    a row, and deliver() never sends for a customer that has one.
    """
    customers = {c["customer_id"]: c for c in state.get("customers", [])}
    for decision in state.get("decisions", []):
        number = decision["customer_id"]
        saved = saved_status(run_id, number)
        if saved and saved[0] != "sending":
            continue
        if saved:
            status, reason = "unknown", STOPPED_WHILE_SENDING
        elif decision["decision"] == "approved":
            status, reason = "cancelled", "the run was cancelled"
        else:
            status, reason = "rejected", "rejected by the reviewer"
        _save(run_id, customers[number], decision["decision"], status, reason,
              decided_by=decision.get("decided_by", ""))


def deliver(run_id: str, decision: Decision, customer: PickedCustomer, draft: Draft,
            problems: list[str], slot: int, template: TemplateCopy | None = None) -> SendResult:
    """Send one email, or say why not. slot is this customer's place among the approved ones."""
    number = customer["customer_id"]

    def result(status: str, reason: str = "") -> SendResult:
        return {"customer_id": number, "status": status, "reason": reason}

    def save(status: str, reason: str = "") -> None:
        # Runs saved by an older version have no decided_by
        _save(run_id, customer, decision["decision"], status, reason, decided_by=decision.get("decided_by", ""))

    # A row from before means this step already ran, then the run stopped
    saved = saved_status(run_id, number)
    if saved:
        status, reason = saved
        if status == "sending":
            reason = STOPPED_WHILE_SENDING
            save("unknown", reason)
            logger.warning("Customer %s: status unknown, not sent again", number)
            return result("unknown", reason)
        return result(status, reason)  # finished before, never send again

    if decision["decision"] != "approved":
        save("rejected", "rejected by the reviewer")
        return result("rejected", "rejected by the reviewer")

    # Check again right before sending
    if problems or check_email(draft, customer, template):
        save("skipped", "the draft has problems")
        return result("skipped", "the draft has problems")

    # It was approved in time, but the run went on after the last valid day
    if template and is_expired(template["valid_until"]):
        save("skipped", "the offer has expired")
        return result("skipped", "the offer has expired")

    addresses = test_addresses()
    if slot >= len(addresses):
        save("skipped", "no test address left")
        return result("skipped", "no test address left")
    address, name = addresses[slot], FIRST_NAMES[slot % len(FIRST_NAMES)]

    subject = SUBJECT_PREFIX + draft["subject"].replace(PLACEHOLDER, name)
    body = draft["body"].replace(PLACEHOLDER, name)
    if "{{" in subject or "{{" in body:
        save("failed", "a placeholder is left")
        return result("failed", "a placeholder is left")

    # Another run may have emailed this customer after this run picked them
    if emailed_in_another_run(run_id, number):
        save("skipped", "already emailed in another run")
        return result("skipped", "already emailed in another run")

    # Saved before the email goes out. If the run stops after this, it is never sent again.
    save("sending")
    status, reason = send_email(address, subject, body, with_reason=True)
    save(status, reason)
    return result(status, reason)
