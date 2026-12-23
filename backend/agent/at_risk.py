"""The at-risk list for the API. It uses the same ranking as pick."""
from agent.nodes import as_customer, load_ranked
from agent.sending import recently_emailed
from database import SessionLocal
from models import AgentEmail


NOT_AN_EMAIL = ("rejected", "skipped", "cancelled")  # no email was tried, so they do not hide an earlier one


def last_statuses(customer_ids: list[int]) -> dict[int, str]:
    with SessionLocal() as db:
        rows = (
            db.query(AgentEmail.customer_id, AgentEmail.status)
            .filter(AgentEmail.customer_id.in_(customer_ids), AgentEmail.status.not_in(NOT_AN_EMAIL))
            .order_by(AgentEmail.time, AgentEmail.id)
        )
        return {row.customer_id: row.status for row in rows}  # a later row replaces an earlier one


def at_risk_customers(risk: str | None, limit: int, offset: int) -> tuple[int, list[dict]]:
    """Return (how many there are, one page of them). Best to win back first."""
    ranked = load_ranked()
    if risk:
        ranked = ranked[ranked["risk"] == risk]
    page = [{**as_customer(row), "risk": row.risk} for row in ranked.iloc[offset:offset + limit].itertuples()]
    statuses = last_statuses([c["customer_id"] for c in page])
    not_now = recently_emailed()
    return len(ranked), [{**c, "last_email_status": statuses.get(c["customer_id"]),
                          "recently_emailed": c["customer_id"] in not_now} for c in page]
