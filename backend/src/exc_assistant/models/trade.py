"""Canonical trade & confirmation models (exact Decimal arithmetic)."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class SettlementDetails(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bic: str
    account: str
    intermediary_bic: str | None = None


class Trade(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    trade_id: str
    uti: str
    instrument: str
    side: str  # BUY | SELL
    quantity: Decimal
    price: Decimal
    currency: str
    trade_date: date
    settlement_date: date
    counterparty_id: str
    status: str = "BOOKED"
    has_amendment_record: bool = False
    amendment_note: str | None = None
    source_id: str = ""
    raw_sha256: str = ""

    @property
    def notional(self) -> Decimal:
        return self.quantity * self.price


class Confirmation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    conf_id: str
    trade_id: str
    uti: str
    quantity: Decimal
    price: Decimal
    currency: str
    settlement_date: date
    settlement_instructions: SettlementDetails
    received_at: datetime
    internal_note: str | None = None
    source_id: str = ""
    raw_sha256: str = ""
    # Preserve Field usage explicit import check
    tags: tuple[str, ...] = Field(default_factory=tuple)
