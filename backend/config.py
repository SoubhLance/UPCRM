"""All settings come from environment variables or backend/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent

# Real environment variables win over the file.
load_dotenv(BACKEND_DIR / ".env")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, "").strip() or default


def env_list(name: str) -> list[str]:
    return [item.strip() for item in env(name).split(",") if item.strip()]


def database_url() -> str:
    url = env("DATABASE_URL")
    if url:
        return url
    db_dir = BACKEND_DIR / "db"
    db_dir.mkdir(exist_ok=True)
    return f"sqlite:///{(db_dir / 'upcrm.db').as_posix()}"


def allowed_origins() -> list[str]:
    origins = [origin.rstrip("/") for origin in env_list("ALLOWED_ORIGINS")]
    if "*" in origins:
        raise ValueError('ALLOWED_ORIGINS must list exact addresses, "*" is not allowed')
    return origins


def docs_enabled() -> bool:
    return env("ENABLE_DOCS").lower() == "true"


def max_upload_bytes() -> int:
    return int(env("MAX_UPLOAD_MB", "20")) * 1024 * 1024


def dry_run() -> bool:
    """Only a clear "false" turns real email on. A typo keeps the safe mode."""
    return env("DRY_RUN", "true").lower() not in ("false", "0", "no", "off")


def test_emails() -> set[str]:
    return {address.lower() for address in env_list("TEST_EMAILS")}
