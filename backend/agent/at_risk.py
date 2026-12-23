"""The at-risk list for the API. It uses the same ranking as pick."""
from agent.nodes import as_customer, load_ranked
from database import SessionLocal
from models import AgentEmail


def risk_levels(scores) -> list[str]:
    """high, medium or low: the top, middle and bottom third of all scores.

    The model's probabilities are too high, but their order is good. So a customer is
    compared with the others, and the score itself is never shown.
    """
    places = scores.rank(pct=True)
    return ["high" if p > 2 / 3 else "medium" if p > 1 / 3 else "low" for p in places]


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
    ranked = ranked.assign(risk=risk_levels(ranked["churn_score"]))
    if risk:
        ranked = ranked[ranked["risk"] == risk]
    page = [{**as_customer(row), "risk": row.risk} for row in ranked.iloc[offset:offset + limit].itertuples()]
    statuses = last_statuses([c["customer_id"] for c in page])
    return len(ranked), [{**c, "last_email_status": statuses.get(c["customer_id"])} for c in page]
