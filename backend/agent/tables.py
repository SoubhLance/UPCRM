"""The agent's own tables, also in a database made by an older version."""
import json
from datetime import date

from sqlalchemy.exc import IntegrityError

from database import SessionLocal, add_missing_column, engine
from models import AgentEmail, AgentRun, CopilotChat, CopilotPlan, OfferTemplate


def _percents(critical: int, high: int, other: int) -> str:
    offers = {"critical": critical, "high": high, "other": other}
    return json.dumps({group: {"type": "percent", "percent": percent} for group, percent in offers.items()})


# The templates a new database starts with
FIRST_TEMPLATES = (
    {"name": "Win back", "occasion": "A friendly hello", "theme_note": "Simple and kind.",
     "offers": _percents(30, 20, 10), "valid_until": None},
    {"name": "Christmas special", "occasion": "Christmas",
     "theme_note": "Warm and festive. Wish them a merry Christmas with their family and friends.",
     "offers": _percents(50, 25, 15), "valid_until": date(2026, 12, 25)},
)


def prepare_tables() -> None:
    """Add what is missing. Rows that are already there do not change. Safe to call many times."""
    for model in (AgentEmail, AgentRun, OfferTemplate, CopilotPlan, CopilotChat):
        model.__table__.create(bind=engine, checkfirst=True)
    # Creating a table does nothing if it exists, so newer columns are added one by one
    add_missing_column(AgentEmail.__table__.c.decided_by)
    add_missing_column(AgentRun.__table__.c.cancelled_by)
    add_missing_column(AgentRun.__table__.c.plan)
    _add_first_templates()


def _add_first_templates() -> None:
    """Only into an empty table. Templates are archived, never deleted, so these do not come back."""
    with SessionLocal() as db:
        if db.query(OfferTemplate.template_id).first():
            return
        db.add_all(OfferTemplate(**fields, archived=False) for fields in FIRST_TEMPLATES)
        try:
            db.commit()
        except IntegrityError:  # another process added them just now
            db.rollback()
