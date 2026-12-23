"""Every test uses a temporary SQLite file. The real database, .env values, email
and AI providers are never used."""
import os
import secrets
import tempfile
from pathlib import Path

import bcrypt
import pytest

_TEMP_DIR = tempfile.TemporaryDirectory(prefix="upcrm-tests-", ignore_cleanup_errors=True)
PASSWORDS = {"admin": secrets.token_urlsafe(12), "viewer": secrets.token_urlsafe(12)}


def _hash(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode()


# Set before the app is imported. These win over backend/.env.
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(Path(_TEMP_DIR.name) / 'test.db').as_posix()}",
    "JWT_SECRET": secrets.token_urlsafe(48),
    "JWT_EXPIRE_MINUTES": "60",
    "ADMIN_EMAIL": "admin@example.com",
    "ADMIN_PASSWORD_HASH": _hash(PASSWORDS["admin"]),
    "VIEWER_EMAIL": "viewer@example.com",
    "VIEWER_PASSWORD_HASH": _hash(PASSWORDS["viewer"]),
    "ALLOWED_ORIGINS": "http://localhost:5173",
    "ENABLE_DOCS": "false",
    "MAX_UPLOAD_MB": "20",
    "DRY_RUN": "true",
    "TEST_EMAILS": "",
    "CAMPAIGN_SUMMARY_EMAIL": "",
    "SMTP_EMAIL": "",
    "SMTP_PASSWORD": "",
    "GEMINI_API_KEY": "",
    "GROQ_API_KEY": "",
})

from fastapi.testclient import TestClient  # noqa: E402

import services.email_service as email_service  # noqa: E402
from agent import runs  # noqa: E402
from database import SessionLocal, engine  # noqa: E402
from main import app  # noqa: E402
from models import Base, Customer  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def smtp(monkeypatch):
    """A fake mail server. Returns the list of messages it got."""
    sent = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, user, password):
            pass

        def sendmail(self, sender, receiver, message):
            sent.append(receiver)

        def quit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", FakeSMTP)
    return sent


@pytest.fixture(autouse=True)
def run_file(tmp_path, monkeypatch):
    """The API saves its runs in a temporary file, never in backend/db/."""
    path = tmp_path / "api_runs.sqlite"
    monkeypatch.setattr(runs, "CHECKPOINT_FILE", path)
    yield path
    for thread in list(runs._threads):
        thread.join(10)


@pytest.fixture
def client():
    return TestClient(app)


def _logged_in(role):
    client = TestClient(app)
    response = client.post(
        "/auth/login", json={"email": f"{role}@example.com", "password": PASSWORDS[role]}
    )
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    return client


@pytest.fixture
def admin():
    return _logged_in("admin")


@pytest.fixture
def viewer():
    return _logged_in("viewer")


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def customers(db):
    """Three customers at 89, 90 and 91 days since the last order."""
    for number, days, segment in ((1, 89, "loyal"), (2, 90, "at_risk"), (3, 91, "churned")):
        db.add(Customer(
            customer_id=number, name=f"Person {number}", email_addr=f"secret{number}@mail.test",
            phone=f"+91974631720{number}", channel_preference="email", segment=segment,
            total_orders=1, total_spent=100.0, days_since_last_order=days,
        ))
    db.commit()
