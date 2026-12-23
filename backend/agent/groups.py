"""Who gets which offer. Decided by code from the churn ranking, never by the LLM."""
from typing import Literal, get_args

Group = Literal["critical", "high", "other"]
GROUPS: tuple[Group, ...] = get_args(Group)
Audience = Literal["all", "critical", "high", "other"]
AUDIENCES: tuple[Audience, ...] = get_args(Audience)
RunAudience = Literal["all", "critical", "high", "other", "chosen"]  # chosen: an admin ticked the customers

LONG_QUIET_DAYS = 180  # quiet for more days than this is a long time


def risk_levels(scores) -> list[str]:
    """high, medium or low: the top, middle and bottom third of all scores.

    The model's probabilities are too high, but their order is good. So a customer is
    compared with the others, and the score itself is never shown.
    """
    places = scores.rank(pct=True)
    return ["high" if p > 2 / 3 else "medium" if p > 1 / 3 else "low" for p in places]


def group_of(risk: str, days_quiet: int) -> Group:
    """critical: high risk and quiet for a long time. high: only one of the two. other: neither."""
    high_risk, long_quiet = risk == "high", days_quiet > LONG_QUIET_DAYS
    if high_risk and long_quiet:
        return "critical"
    return "high" if high_risk or long_quiet else "other"
