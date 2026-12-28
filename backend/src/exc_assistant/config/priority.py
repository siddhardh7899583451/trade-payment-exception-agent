"""Versioned deterministic priority & severity configuration."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from exc_assistant.models.enums import Severity


class ValueBand(BaseModel):
    """EUR-equivalent notional/amount band."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    min_eur: Decimal
    score: int
    label: str


class UrgencyBand(BaseModel):
    """Hours-to-settlement-cutoff urgency band."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_hours: Decimal
    score: int
    label: str


class PriorityConfig(BaseModel):
    """Deterministic SLA priority formula: value_band + urgency_band."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    taxonomy_version: str = "taxonomy-1.0.0"
    value_bands: tuple[ValueBand, ...] = (
        ValueBand(min_eur=Decimal("1000000"), score=50, label=">=1M"),
        ValueBand(min_eur=Decimal("100000"), score=35, label="100k-1M"),
        ValueBand(min_eur=Decimal("10000"), score=20, label="10k-100k"),
        ValueBand(min_eur=Decimal("0"), score=10, label="<10k"),
    )
    urgency_bands: tuple[UrgencyBand, ...] = (
        UrgencyBand(max_hours=Decimal("2"), score=40, label="<=2h"),
        UrgencyBand(max_hours=Decimal("8"), score=25, label="<=8h"),
        UrgencyBand(max_hours=Decimal("24"), score=15, label="<=24h"),
        UrgencyBand(max_hours=Decimal("999999"), score=5, label=">24h"),
    )
    critical_score: int = 75
    high_score: int = 45
    medium_score: int = 25

    def score_to_severity(self, score: int) -> Severity:
        if score >= self.critical_score:
            return Severity.CRITICAL
        if score >= self.high_score:
            return Severity.HIGH
        if score >= self.medium_score:
            return Severity.MEDIUM
        return Severity.LOW


DEFAULT_PRIORITY_CONFIG = PriorityConfig()
