"""Canonical reference data models: counterparties, SSIs, cut-off calendar, FX rates."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class Counterparty(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    counterparty_id: str
    legal_name: str
    country: str
    bic: str
    default_currency: str
    lei: str | None = None


class SettlementInstruction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ssi_id: str
    counterparty_id: str
    currency: str
    bic: str
    account: str
    intermediary_bic: str | None = None
    valid_from: date
    valid_to: date | None = None
    is_active: bool = True

    def is_valid_on(self, target: date) -> bool:
        if not self.is_active:
            return False
        if target < self.valid_from:
            return False
        if self.valid_to is not None and target > self.valid_to:
            return False
        return True


class CutoffRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: str
    timezone_name: str = "UTC"
    cutoff_hour: int
    cutoff_minute: int = 0
    holidays: tuple[date, ...] = ()


class FxRates(BaseModel):
    """FX-to-EUR rates used solely for deterministic priority value-banding."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    as_of: date
    to_eur: dict[str, Decimal]

    def convert_to_eur(self, amount: Decimal, currency: str) -> Decimal:
        code = currency.upper()
        if code == "EUR":
            return amount
        rate = self.to_eur.get(code)
        if rate is None:
            raise ValueError(f"Unsupported currency for FX conversion: {code}")
        return (amount * rate).quantize(Decimal("0.01"))


class ReferenceData(BaseModel):
    """Bundle of reference static loaded for deterministic reconciliation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    counterparties: dict[str, Counterparty]
    ssis: tuple[SettlementInstruction, ...]
    cutoff_rules: dict[str, CutoffRule]
    fx_rates: FxRates
