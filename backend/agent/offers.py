"""The offers, their rules, and the lines about them in the email.

Only this file writes an offer in words. The LLM never sees one and never writes one.
"""
from datetime import date
from typing import Annotated, Literal, Union

from pydantic import (BaseModel, ConfigDict, Field, StrictInt, TypeAdapter, ValidationError, field_validator,
                      model_validator)

from agent.groups import Group

MAX_PERCENT_OFF = 50  # the most any offer may take off, for every type
MAX_AMOUNT = 10_000
CURRENCY = "$"


def _amount(value: int, what: str) -> int:
    if not 1 <= value <= MAX_AMOUNT:
        raise ValueError(f"{what} must be from {CURRENCY}1 to {CURRENCY}{MAX_AMOUNT:,}")
    return value


class _Offer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PercentOff(_Offer):
    type: Literal["percent"]
    percent: StrictInt

    @field_validator("percent")
    @classmethod
    def _percent_is_allowed(cls, value):
        if value < 1:
            raise ValueError("The discount must be at least 1%")
        if value > MAX_PERCENT_OFF:
            raise ValueError(f"{value}% is too much, the maximum is {MAX_PERCENT_OFF}% off")
        return value


class FreeDelivery(_Offer):
    type: Literal["free_delivery"]
    above: StrictInt

    @field_validator("above")
    @classmethod
    def _above_is_allowed(cls, value):
        return _amount(value, "The order amount")


class MoneyOff(_Offer):
    type: Literal["money_off"]
    amount: StrictInt
    above: StrictInt

    @field_validator("amount", "above")
    @classmethod
    def _amounts_are_allowed(cls, value, info):
        return _amount(value, "The money off" if info.field_name == "amount" else "The order amount")

    @model_validator(mode="after")
    def _not_more_than_the_maximum(self):
        # The smallest order gets the biggest part off
        if self.amount * 100 > self.above * MAX_PERCENT_OFF:
            raise ValueError(f"{CURRENCY}{self.amount} off above {CURRENCY}{self.above} can be more than "
                             f"{MAX_PERCENT_OFF}% off, which is the maximum")
        return self


Offer = Annotated[Union[PercentOff, FreeDelivery, MoneyOff], Field(discriminator="type")]


def check_offer(offer: dict) -> dict:
    """The same offer, or a ValueError that says why it is not allowed."""
    try:
        return TypeAdapter(Offer).validate_python(offer).model_dump()
    except ValidationError as error:
        raise ValueError(error.errors()[0]["msg"].removeprefix("Value error, ")) from None


class GroupOffers(BaseModel):
    """One offer for each group."""
    model_config = ConfigDict(extra="forbid")
    critical: Offer
    high: Offer
    other: Offer


# Runs from before there were templates have no offer in their state. All of them used this one.
OLD_OFFER = {"type": "percent", "percent": 10}


def offer_for(template: dict | None, group: Group | None) -> dict:
    """The offer of one customer, from the copy of the template in the run's state."""
    return template["offers"][group] if template and group else OLD_OFFER


def offer_text(offer: dict) -> str:
    """Short, for example "30% off". No rules here, so an old run still opens if the maximum changes."""
    if offer["type"] == "percent":
        return f"{offer['percent']}% off"
    if offer["type"] == "free_delivery":
        return f"free delivery above {CURRENCY}{offer['above']:,}"
    return f"{CURRENCY}{offer['amount']:,} off above {CURRENCY}{offer['above']:,}"


def offer_line(offer: dict) -> str:
    # Demo wording: the shop has no real discount system yet. Change it when one exists.
    what, _, above = offer_text(offer).partition(" above ")
    return (f"Your {what} is already on your account and applies to your next order"
            + (f" above {above}." if above else "."))


# --- The last valid day ---

def today() -> date:
    return date.today()


def is_expired(valid_until: str | None) -> bool:
    """valid_until is a day like "2026-12-25". The offer still counts on that day."""
    return valid_until is not None and today() > date.fromisoformat(valid_until)


def valid_line(valid_until: str) -> str:
    day = date.fromisoformat(valid_until)
    return f"Valid until {day.day} {day:%B} {day.year}."
