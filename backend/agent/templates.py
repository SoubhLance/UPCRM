"""Offer templates: list, create, edit, copy and archive. A run gets its own copy, see copy_for_run."""
import json
import re
from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from agent.checks import offer_or_contact_words
from agent.groups import GROUPS
from agent.offers import GroupOffers, is_expired, offer_text, today
from agent.tables import prepare_tables
from database import SessionLocal
from models import OfferTemplate

NAME_LENGTH = 60
NOTE_LENGTH = 300


class TemplateNotFound(Exception):
    pass


class TemplateConflict(Exception):
    """The template cannot be used or changed like this."""


class TemplateFields(BaseModel):
    """What an admin fills in. The occasion and the theme note go to the LLM, the rest never does."""
    model_config = ConfigDict(extra="forbid")

    name: str
    occasion: str
    theme_note: str = ""
    offers: GroupOffers
    valid_until: Optional[date] = None

    @field_validator("name", "occasion", "theme_note")
    @classmethod
    def _text_is_allowed(cls, value, info):
        what = {"name": "The name", "occasion": "The occasion", "theme_note": "The theme note"}[info.field_name]
        value = " ".join(value.split())
        longest = NOTE_LENGTH if info.field_name == "theme_note" else NAME_LENGTH
        if not value and info.field_name != "theme_note":
            raise ValueError(f"{what} is missing")
        if len(value) > longest:
            raise ValueError(f"{what} can have at most {longest} characters")
        if info.field_name != "name" and (words := offer_or_contact_words(value)):
            raise ValueError(f"{what} goes to the AI, so it cannot have offers, dates, links or contact details: "
                             f"{', '.join(words)}")
        if "@" in value:
            raise ValueError(f"{what} cannot have an email address")
        return value

    @field_validator("valid_until")
    @classmethod
    def _not_in_the_past(cls, value):
        if value is not None and value < today():
            raise ValueError("The last valid day is in the past")
        return value


def _session():
    prepare_tables()
    return SessionLocal()


def _get(db, template_id: int) -> OfferTemplate:
    row = db.get(OfferTemplate, template_id)
    if row is None:
        raise TemplateNotFound(f"No template with ID {template_id}")
    return row


def _day(row: OfferTemplate) -> str | None:
    return row.valid_until.isoformat() if row.valid_until else None


def _shown(row: OfferTemplate) -> dict:
    offers = json.loads(row.offers)
    return {
        "template_id": row.template_id, "name": row.name, "occasion": row.occasion, "theme_note": row.theme_note,
        "offers": offers, "offer_texts": {group: offer_text(offers[group]) for group in GROUPS},
        "valid_until": _day(row), "expired": is_expired(_day(row)), "archived": row.archived,
    }


def _name_is_taken(db, name: str, but_not: int | None = None) -> bool:
    rows = db.query(OfferTemplate.template_id).filter(func.lower(OfferTemplate.name) == name.lower())
    return any(row.template_id != but_not for row in rows)


def _save(db, row: OfferTemplate) -> dict:
    taken = TemplateConflict(f'There is already a template with the name "{row.name}". It can be an archived one.')
    with db.no_autoflush:
        if _name_is_taken(db, row.name, but_not=row.template_id):
            raise taken
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # someone else saved the same name just now
        db.rollback()
        raise taken from None
    return _shown(row)


def _fill(row: OfferTemplate, fields: TemplateFields) -> OfferTemplate:
    row.name, row.occasion, row.theme_note = fields.name, fields.occasion, fields.theme_note
    row.offers, row.valid_until = fields.offers.model_dump_json(), fields.valid_until
    return row


def list_templates() -> list[dict]:
    with _session() as db:
        return [_shown(row) for row in db.query(OfferTemplate).order_by(OfferTemplate.template_id)]


def create_template(fields: TemplateFields) -> dict:
    with _session() as db:
        return _save(db, _fill(OfferTemplate(archived=False), fields))


def edit_template(template_id: int, fields: TemplateFields) -> dict:
    """Runs that were started before have their own copy, so they do not change."""
    with _session() as db:
        row = _get(db, template_id)
        if row.archived:
            raise TemplateConflict("An archived template cannot be edited. Copy it instead.")
        return _save(db, _fill(row, fields))


def copy_template(template_id: int) -> dict:
    """A new template with the same content, also from an archived or expired one."""
    with _session() as db:
        old = _get(db, template_id)
        base = re.sub(r" \(copy(?: \d+)?\)$", "", old.name)
        number = 1
        while True:
            end = " (copy)" if number == 1 else f" (copy {number})"
            name = base[:NAME_LENGTH - len(end)] + end
            if not _name_is_taken(db, name):
                break
            number += 1
        return _save(db, OfferTemplate(name=name, occasion=old.occasion, theme_note=old.theme_note,
                                       offers=old.offers, valid_until=old.valid_until, archived=False))


def archive_template(template_id: int) -> dict:
    """It stays in the list, but no new run can use it."""
    with _session() as db:
        row = _get(db, template_id)
        row.archived = True
        db.commit()
        return _shown(row)


def copy_for_run(template_id: int) -> dict:
    """What goes into the run's state. Raises TemplateConflict if the template cannot be used."""
    with _session() as db:
        row = _get(db, template_id)
        if row.archived:
            raise TemplateConflict(f'The template "{row.name}" is archived, choose another one')
        if is_expired(_day(row)):
            raise TemplateConflict(f'The template "{row.name}" has expired, its last day was {_day(row)}')
        try:  # again, because the maximum or the database can have changed since it was saved
            offers = GroupOffers.model_validate_json(row.offers).model_dump()
        except ValidationError:
            raise TemplateConflict(f'The template "{row.name}" has an offer that is not allowed, edit it first') from None
        return {"template_id": row.template_id, "name": row.name, "occasion": row.occasion,
                "theme_note": row.theme_note, "offers": offers, "valid_until": _day(row)}


def find_template(name_or_id: str) -> int:
    """For the terminal."""
    templates = list_templates()
    for t in templates:
        if name_or_id.casefold() in (str(t["template_id"]), t["name"].casefold()):
            return t["template_id"]
    usable = ", ".join(f'{t["template_id"]} "{t["name"]}"' for t in templates if not t["archived"] and not t["expired"])
    raise TemplateNotFound(f'No template "{name_or_id}". You can use: {usable or "none"}')
