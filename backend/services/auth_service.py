from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt

from config import env

ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32
MAX_PASSWORD_BYTES = 72  # bcrypt cannot use more


class LoginNotConfigured(Exception):
    """A needed value is missing in backend/.env."""


@dataclass(frozen=True)
class User:
    email: str
    role: str


def hash_password(password: str) -> str:
    raw = password.encode()
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError(f"The password is too long (max {MAX_PASSWORD_BYTES} bytes).")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode()


# Checked when the email is unknown, so both cases take the same time
_DUMMY_HASH = hash_password("not a real password")


def _password_matches(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:  # password too long, or the hash is not a bcrypt hash
        return False


def _users() -> dict[str, tuple[User, str]]:
    """The two accounts from .env. An account without a real hash does not exist."""
    users = {}
    for role in ("viewer", "admin"):
        email = env(f"{role.upper()}_EMAIL").lower()
        password_hash = env(f"{role.upper()}_PASSWORD_HASH")
        if email and password_hash.startswith("$2"):
            users[email] = (User(email, role), password_hash)
    return users


def _secret() -> str:
    secret = env("JWT_SECRET")
    if len(secret) < MIN_SECRET_LENGTH:
        raise LoginNotConfigured(
            f"JWT_SECRET is missing or shorter than {MIN_SECRET_LENGTH} characters in backend/.env"
        )
    return secret


def authenticate(email: str, password: str) -> Optional[User]:
    users = _users()
    if not users:
        raise LoginNotConfigured("No account with a password hash is set in backend/.env")
    user, password_hash = users.get(email.strip().lower(), (None, _DUMMY_HASH))
    return user if _password_matches(password, password_hash) and user else None


def create_token(user: User) -> tuple[str, int]:
    """Return (token, lifetime in seconds)."""
    lifetime = timedelta(minutes=int(env("JWT_EXPIRE_MINUTES", "60")))
    now = datetime.now(timezone.utc)
    claims = {"sub": user.email, "role": user.role, "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM), int(lifetime.total_seconds())


def user_from_token(token: str) -> Optional[User]:
    try:
        claims = jwt.decode(
            token, _secret(), algorithms=[ALGORITHM], options={"require": ["sub", "role", "exp"]}
        )
    except jwt.InvalidTokenError:
        return None
    # The account must still exist in .env with the same role
    user, _ = _users().get(claims["sub"], (None, ""))
    return user if user and user.role == claims["role"] else None
