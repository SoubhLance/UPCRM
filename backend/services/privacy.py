import logging
import re
from typing import Optional


def mask_email(value: Optional[str]) -> Optional[str]:
    """john@gmail.com -> j***@gmail.com"""
    if not value:
        return value
    name, at, domain = value.rpartition("@")
    return f"{name[0]}***@{domain}" if at and name else "***"


def mask_phone(value: Optional[str]) -> Optional[str]:
    """+919746317213 -> ********13"""
    if not value:
        return value
    digits = re.sub(r"\D", "", value)
    return f"********{digits[-2:]}" if len(digits) > 4 else "***"


class HideQueryString(logging.Filter):
    """Uvicorn logs full URLs, and an admin may search by email or phone.
    This keeps only the path: /customers?search=... -> /customers"""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3:
            args = list(record.args)
            args[2] = str(args[2]).split("?", 1)[0]
            record.args = tuple(args)
        return True
