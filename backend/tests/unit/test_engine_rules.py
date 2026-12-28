"""Targeted unit tests for camt.056 round-trip, cut-off calendar, and priority formula."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from exc_assistant.engine.calendar import effective_cutoff_dt, is_past_cutoff
from exc_assistant.engine.priority import compute_priority
from exc_assistant.fixtures.xml_templates import build_camt056_xml
from exc_assistant.ingest.iso20022_parser import parse_iso20022_message
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.enums import MessageType, Severity
from exc_assistant.models.reference import CutoffRule


def test_camt056_xsd_and_parse_round_trip() -> None:
    xml = build_camt056_xml(
        assignment_id="ASGN-001",
        created_at_iso="2026-10-07T11:00:00+00:00",
        cancel_id="CXL-001",
        orgnl_msg_id="PACS008-001",
        orgnl_end_to_end_id="E2E-001",
        orgnl_uetr="11111111-2222-4333-a444-555555555555",
        amount=Decimal("12500.00"),
        currency="EUR",
        reason_code="DUPL",
    )
    validator = XsdValidator(Path("data/xsd"))
    res = validator.validate(xml, "camt.056")
    assert res.valid, res.errors
    msg = parse_iso20022_message(xml, "camt.056")
    assert msg.msg_type == MessageType.CAMT_056
    assert msg.amount == Decimal("12500.00")
    assert msg.reject_reason == "DUPL"


def test_holiday_and_weekend_cutoff_shifting() -> None:
    rule = CutoffRule(
        currency="EUR",
        timezone_name="UTC",
        cutoff_hour=15,
        cutoff_minute=0,
        holidays=(date(2026, 10, 5),),
    )
    eff = effective_cutoff_dt(date(2026, 10, 3), rule)  # Sat -> Tue Oct 6
    assert eff == datetime(2026, 10, 6, 15, 0, tzinfo=UTC)
    assert not is_past_cutoff(datetime(2026, 10, 6, 15, 0, tzinfo=UTC), date(2026, 10, 3), rule, inclusive=True)
    assert is_past_cutoff(datetime(2026, 10, 6, 15, 1, tzinfo=UTC), date(2026, 10, 3), rule, inclusive=True)


def test_priority_ordering_sanity() -> None:
    hi_score, hi_sev = compute_priority(Decimal("1500000"), Decimal("1.5"))
    lo_score, lo_sev = compute_priority(Decimal("5000"), Decimal("48.0"))
    assert hi_score > lo_score
    assert hi_sev == Severity.CRITICAL
    assert lo_sev == Severity.LOW
