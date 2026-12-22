from sqlalchemy import create_engine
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

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
