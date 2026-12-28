"""Tests for typed Pydantic contracts & Decimal discipline."""

from datetime import date
from decimal import Decimal

import pytest
from exc_assistant.models.enums import OPERATIONAL_EXCEPTION_CODES, ExceptionCode, RootCauseCode
from exc_assistant.models.trade import Trade
from pydantic import ValidationError


def test_taxonomy_counts() -> None:
    assert len(OPERATIONAL_EXCEPTION_CODES) == 16
    assert ExceptionCode.NEEDS_MANUAL not in OPERATIONAL_EXCEPTION_CODES
    assert len(RootCauseCode) == 14


def test_trade_notional_uses_exact_decimal() -> None:
    t = Trade(
        trade_id="T-1",
        uti="UTI-1",
        instrument="DE0007164600",
        side="BUY",
        quantity=Decimal("1000"),
        price=Decimal("0.10"),
        currency="EUR",
        trade_date=date(2026, 10, 5),
        settlement_date=date(2026, 10, 7),
        counterparty_id="CP-ALPHA",
    )
    assert isinstance(t.notional, Decimal)
    assert t.notional == Decimal("100.00")


def test_models_forbid_extra_fields() -> None:
    with pytest.raises(ValidationError):
        Trade(
            trade_id="T-1",
            uti="UTI-1",
            instrument="DE0007164600",
            side="BUY",
            quantity=Decimal("1"),
            price=Decimal("10"),
            currency="EUR",
            trade_date=date(2026, 10, 5),
            settlement_date=date(2026, 10, 7),
            counterparty_id="CP-ALPHA",
            unknown_hallucinated_field="boom",  # type: ignore[call-arg]
        )
