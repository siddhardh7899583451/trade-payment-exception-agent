"""Deterministic SLA priority & severity calculation."""

from decimal import Decimal

from exc_assistant.config.priority import DEFAULT_PRIORITY_CONFIG, PriorityConfig
from exc_assistant.models.enums import Severity


def compute_priority(
    eur_equivalent: Decimal,
    hours_left: Decimal,
    config: PriorityConfig = DEFAULT_PRIORITY_CONFIG,
) -> tuple[int, Severity]:
    """Return (priority_score, Severity) from versioned value + urgency bands."""
    value_score = 0
    for band in config.value_bands:
        if eur_equivalent >= band.min_eur:
            value_score = band.score
            break

    urgency_score = 0
    for u_band in config.urgency_bands:
        if hours_left <= u_band.max_hours:
            urgency_score = u_band.score
            break

    score = value_score + urgency_score
    return score, config.score_to_severity(score)
