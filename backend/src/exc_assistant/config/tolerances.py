"""Versioned deterministic tolerance configuration."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class ToleranceConfig(BaseModel):
    """Exact Decimal tolerances used by the deterministic reconciliation engine."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rules_version: str = "rules-1.0.0"
    price_tolerance_bps: Decimal = Decimal("1.0")  # 1 basis point = 0.01%
    quantity_tolerance: Decimal = Decimal("0")
    amount_minor_unit_tolerance: Decimal = Decimal("0.00")
    confirmation_cutoff_hour_utc: int = 16
    confirmation_cutoff_days: int = 1  # T+1
    cutoff_inclusive: bool = True  # payment exactly at cut-off passes
    name_normalize_diacritics: bool = True


DEFAULT_TOLERANCE_CONFIG = ToleranceConfig()
