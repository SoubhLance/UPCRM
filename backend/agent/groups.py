"""Who gets which offer. Decided by code from the churn ranking, never by the LLM."""
from typing import Literal, get_args

Group = Literal["critical", "high", "other"]
GROUPS: tuple[Group, ...] = get_args(Group)
Audience = Literal["all", "critical", "high", "other"]
AUDIENCES: tuple[Audience, ...] = get_args(Audience)

CRITICAL_DAYS = 180  # high risk and quiet for more days than this is critical


def risk_levels(scores) -> list[str]:
    """high, medium or low: the top, middle and bottom third of all scores.

    The model's probabilities are too high, but their order is good. So a customer is
    compared with the others, and the score itself is never shown.
    """
    places = scores.rank(pct=True)
    return ["high" if p > 2 / 3 else "medium" if p > 1 / 3 else "low" for p in places]


def group_of(risk: str, days_quiet: int) -> Group:
    if risk != "high":
        return "other"
    return "critical" if days_quiet > CRITICAL_DAYS else "high"
