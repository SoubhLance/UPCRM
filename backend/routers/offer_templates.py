"""The offer templates for the win-back agent, for admins only.

A template is never deleted, only archived. Every rule for an offer is in agent/offers.py.
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, status

from agent import templates
from agent.offers import MAX_PERCENT_OFF
from agent.templates import TemplateFields
from dependencies import require_admin
from routers.winback import DryRunRoute, WithDryRun, _call

router = APIRouter(
    prefix="/agent/templates", tags=["Offer templates"], dependencies=[Depends(require_admin)],
    route_class=DryRunRoute,
)


class Template(WithDryRun):
    template_id: int
    name: str
    occasion: str
    theme_note: str
    offers: dict[str, dict]
    offer_texts: dict[str, str]  # the same offers in words, by group
    valid_until: Optional[date] = None
    expired: bool
    archived: bool


class TemplateList(WithDryRun):
    max_percent_off: int = MAX_PERCENT_OFF
    templates: list[Template]


@router.get("", response_model=TemplateList)
def list_templates():
    """All templates, also the archived and expired ones."""
    return {"templates": templates.list_templates()}


@router.post("", response_model=Template, status_code=status.HTTP_201_CREATED)
def create_template(body: TemplateFields):
    return _call(templates.create_template, body)


@router.post("/{template_id}", response_model=Template)
def edit_template(template_id: int, body: TemplateFields):
    """Replace the content. Runs that were started before keep what they had."""
    return _call(templates.edit_template, template_id, body)


@router.post("/{template_id}/copy", response_model=Template, status_code=status.HTTP_201_CREATED)
def copy_template(template_id: int):
    return _call(templates.copy_template, template_id)


@router.post("/{template_id}/archive", response_model=Template)
def archive_template(template_id: int):
    return _call(templates.archive_template, template_id)
