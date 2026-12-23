"""The two agent tables, also in a database made by an older version."""
from database import add_missing_column, engine
from models import AgentEmail, AgentRun


def prepare_tables() -> None:
    """Add what is missing. Rows that are already there do not change. Safe to call many times."""
    for table in (AgentEmail.__table__, AgentRun.__table__):
        table.create(bind=engine, checkfirst=True)
    # Creating a table does nothing if it exists, so newer columns are added one by one
    add_missing_column(AgentEmail.__table__.c.decided_by)
    add_missing_column(AgentRun.__table__.c.cancelled_by)
