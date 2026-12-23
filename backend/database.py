from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import declarative_base, sessionmaker

from config import database_url

DATABASE_URL = database_url()

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    # Database errors must not print emails and phones into the logs
    hide_parameters=True,
    # Campaigns write from a background thread, so SQLite waits for its turn
    connect_args={"check_same_thread": False, "timeout": 30}
    if DATABASE_URL.startswith("sqlite")
    else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def add_missing_column(column):
    """Add a new optional column to a table made by an older version. No existing data changes.

    Safe to call many times, and when two processes start at once.
    """
    table = column.table.name

    def exists():
        return column.name in {c["name"] for c in inspect(engine).get_columns(table)}

    if exists():
        return
    column_type = column.type.compile(engine.dialect)
    try:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column.name} {column_type}"))
    except DBAPIError:
        if not exists():  # another process may have added it first
            raise


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
