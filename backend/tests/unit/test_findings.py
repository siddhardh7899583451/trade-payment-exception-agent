"""Unit tests for structured investigation findings, reason codes, and tolerance/date-window edges."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from exc_assistant.config.tolerances import ToleranceConfig
from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.fixtures.reference_gen import build_reference_data
from exc_assistant.fixtures.xml_templates import build_pacs008_xml
from exc_assistant.models.enums import (
    Category,
    ExceptionCode,
    FindingStatus,
    ReconciliationReasonCode,
)
from exc_assistant.models.labels import CaseBundle, RawAttachment
from exc_assistant.models.payment import PaymentInstruction
from exc_assistant.models.reference import SettlementInstruction
from exc_assistant.models.trade import Confirmation, SettlementDetails, Trade

XSD_DIR = Path("data/xsd")
REF = build_reference_data()
UETR = "11111111-2222-4333-a444-555555555555"


def _trade_bundle(
    *,
    price: Decimal = Decimal("100.00"),
    conf_price: Decimal = Decimal("100.00"),
    trade_date: date = date(2026, 10, 6),
    conf_date: date = date(2026, 10, 7),
    include_conf: bool = True,
    reference_now: datetime = datetime(2026, 10, 7, 12, 0, tzinfo=UTC),
) -> CaseBundle:
    ssi = REF.ssis[0]
    trade = Trade(
        trade_id="T-EDGE-001",
        uti="UTI-EDGE-001",
        instrument="DE0007164600",
        side="BUY",
        quantity=Decimal("100"),
        price=price,
        currency="EUR",
        trade_date=trade_date,
        settlement_date=date(2026, 10, 7),
        counterparty_id="CP-ALPHA",
    )
    confs: tuple[Confirmation, ...] = ()
    if include_conf:
        confs = (
            Confirmation(
                conf_id="CONF-EDGE-001",
                trade_id="T-EDGE-001",
                uti="UTI-EDGE-001",
                quantity=Decimal("100"),
                price=conf_price,
                currency="EUR",
                settlement_date=date(2026, 10, 7),
                settlement_instructions=SettlementDetails(bic=ssi.bic, account=ssi.account),
                received_at=datetime(2026, 10, 7, 9, 0, tzinfo=UTC),
            ),
        )
    return CaseBundle(
        case_id="trd-edge-001",
        category=Category.TRADE,
        reference_now=reference_now,
        trades=(trade,),
        confirmations=confs,
    )


def _payment_xml(amount: Decimal, created_iso: str = "2026-10-07T10:00:00+00:00") -> str:
    return build_pacs008_xml(
        msg_id="PACS008-EDGE-001",
        created_at_iso=created_iso,
        end_to_end_id="E2E-EDGE-001",
        uetr=UETR,
        amount=amount,
        currency="EUR",
        value_date_iso="2026-10-07",
        debtor_name="Nordic Synthetic Bank AG",
        creditor_name="Alpha Capital Markets GmbH",
        creditor_iban="DE89370400440532013000",
        creditor_bic="ALPHDEFFXXX",
        charge_bearer="SHAR",
        purpose_code="TRAD",
    )


def _payment_bundle(amount: Decimal, msg_amount: Decimal, created_iso: str = "2026-10-07T10:00:00+00:00") -> CaseBundle:
    inst = PaymentInstruction(
        instruction_id="PI-EDGE-001",
        uetr=UETR,
        end_to_end_id="E2E-EDGE-001",
        amount=amount,
        currency="EUR",
        debtor_name="Nordic Synthetic Bank AG",
        creditor_name="Alpha Capital Markets GmbH",
        creditor_iban="DE89370400440532013000",
        creditor_bic="ALPHDEFFXXX",
        charge_bearer="SHAR",
        counterparty_id="CP-ALPHA",
        value_date=date(2026, 10, 7),
        created_at=datetime(2026, 10, 7, 10, 0, tzinfo=UTC),
    )
    att = RawAttachment(
        filename="edge.xml",
        format="xml",
        msg_type="pacs.008",
        content=_payment_xml(msg_amount, created_iso=created_iso),
    )
    return CaseBundle(
        case_id="pay-edge-001",
        category=Category.PAYMENT,
        reference_now=datetime(2026, 10, 7, 12, 0, tzinfo=UTC),
        payment_instructions=(inst,),
        raw_messages=(att,),
    )


def _finding(findings, rule_id):
    return next(f for f in findings if f.rule_id == rule_id)


def test_trade_findings_tolerances_and_matched_mismatched_evidence() -> None:
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)

    exact = engine.reconcile_case(_trade_bundle(), REF)
    assert exact.matched
    assert exact.confidence == Decimal("1.00")
    price_f = _finding(exact.findings, "TRD-PRC-001")
    assert price_f.status == FindingStatus.MATCHED
    assert price_f.reason_code == ReconciliationReasonCode.EXACT_MATCH
    assert price_f.matched == ("price",)

    # Exactly at the 1.0 bps tolerance boundary passes ("within tolerance").
    at_tol = engine.reconcile_case(_trade_bundle(conf_price=Decimal("100.01")), REF)
    assert at_tol.matched
    at_f = _finding(at_tol.findings, "TRD-PRC-001")
    assert at_f.status == FindingStatus.MATCHED
    assert at_f.reason_code == ReconciliationReasonCode.WITHIN_TOLERANCE

    # 2 bps breaches tolerance -> mismatch with reason code + evidence refs.
    over = engine.reconcile_case(_trade_bundle(conf_price=Decimal("100.02")), REF)
    assert not over.matched
    assert ExceptionCode.TRD_PRICE_MISMATCH in over.exception_codes
    over_f = _finding(over.findings, "TRD-PRC-001")
    assert over_f.status == FindingStatus.MISMATCHED
    assert over_f.reason_code == ReconciliationReasonCode.OUTSIDE_TOLERANCE
    assert over_f.mismatched == ("price",)
    assert len(over_f.evidence_refs) == 2


def test_confirmation_date_window_edge_and_missing_evidence() -> None:
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)

    # Trade date 2026-10-06 -> deadline 2026-10-07T16:00:00Z; exact deadline is not expired.
    before = engine.reconcile_case(
        _trade_bundle(include_conf=False, reference_now=datetime(2026, 10, 7, 16, 0, tzinfo=UTC)),
        REF,
    )
    assert before.matched
    before_f = _finding(before.findings, "TRD-CONF-001")
    assert before_f.status == FindingStatus.MISSING_EVIDENCE
    assert before_f.reason_code == ReconciliationReasonCode.MISSING_CONFIRMATION
    assert before_f.missing_evidence == ("confirmation",)
    assert before.confidence == Decimal("0.60")

    # One second past the deadline -> DATE_WINDOW_EXPIRED and missing-confirmation exception.
    after = engine.reconcile_case(
        _trade_bundle(include_conf=False, reference_now=datetime(2026, 10, 7, 16, 0, 1, tzinfo=UTC)),
        REF,
    )
    assert not after.matched
    assert ExceptionCode.TRD_MISSING_CONFIRMATION in after.exception_codes
    after_f = _finding(after.findings, "TRD-CONF-001")
    assert after_f.status == FindingStatus.MISMATCHED
    assert after_f.reason_code == ReconciliationReasonCode.DATE_WINDOW_EXPIRED
    assert after.confidence == Decimal("0.95")


def test_ssi_validity_window_is_inclusive_on_valid_to() -> None:
    ssi = SettlementInstruction(
        ssi_id="SSI-EDGE",
        counterparty_id="CP-ALPHA",
        currency="EUR",
        bic="ALPHDEFFXXX",
        account="DE89370400440532013000",
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 10, 7),
    )
    assert ssi.is_valid_on(date(2026, 1, 1))
    assert ssi.is_valid_on(date(2026, 10, 7))
    assert not ssi.is_valid_on(date(2026, 10, 8))

    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    # Trade settlement_date is 2026-10-07 -> inclusive valid_to keeps the SSI usable.
    clean = engine.reconcile_case(_trade_bundle(), REF)
    assert _finding(clean.findings, "TRD-SSI-001").status == FindingStatus.MATCHED


def test_payment_amount_tolerance_and_cutoff_inclusive_boundary() -> None:
    engine_default = ReconciliationEngine(xsd_dir=XSD_DIR)
    strict = engine_default.reconcile_case(
        _payment_bundle(Decimal("12500.00"), Decimal("12500.01")), REF
    )
    assert not strict.matched
    assert ExceptionCode.PAY_AMOUNT_MISMATCH in strict.exception_codes
    strict_f = _finding(strict.findings, "PAY-AMT-001")
    assert strict_f.reason_code == ReconciliationReasonCode.AMOUNT_MISMATCH
    assert strict_f.mismatched == ("amount", "currency")

    toleranced = ReconciliationEngine(
        xsd_dir=XSD_DIR,
        tolerance_config=ToleranceConfig(amount_minor_unit_tolerance=Decimal("0.01")),
    )
    within = toleranced.reconcile_case(
        _payment_bundle(Decimal("12500.00"), Decimal("12500.01")), REF
    )
    assert within.matched
    within_f = _finding(within.findings, "PAY-AMT-001")
    assert within_f.status == FindingStatus.MATCHED
    assert within_f.reason_code == ReconciliationReasonCode.WITHIN_TOLERANCE

    # EUR cutoff is 15:00 UTC; exactly at cutoff passes (inclusive), one second later misses.
    at_cutoff = engine_default.reconcile_case(
        _payment_bundle(
            Decimal("12500.00"),
            Decimal("12500.00"),
            created_iso="2026-10-07T15:00:00+00:00",
        ),
        REF,
    )
    assert at_cutoff.matched
    assert _finding(at_cutoff.findings, "PAY-CUT-001").status == FindingStatus.MATCHED

    past_cutoff = engine_default.reconcile_case(
        _payment_bundle(
            Decimal("12500.00"),
            Decimal("12500.00"),
            created_iso="2026-10-07T15:00:01+00:00",
        ),
        REF,
    )
    assert not past_cutoff.matched
    assert ExceptionCode.PAY_CUTOFF_MISSED in past_cutoff.exception_codes
    cutoff_f = _finding(past_cutoff.findings, "PAY-CUT-001")
    assert cutoff_f.status == FindingStatus.MISMATCHED
    assert cutoff_f.reason_code == ReconciliationReasonCode.CUTOFF_MISSED


@pytest.mark.parametrize(
    ("status", "expected_rule"),
    [
        (FindingStatus.MATCHED, "PAY-AMT-001"),
        (FindingStatus.MISMATCHED, "PAY-BEN-001"),
    ],
)
def test_findings_are_typed_and_json_serializable(
    status: FindingStatus, expected_rule: str
) -> None:
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    bundle = _payment_bundle(Decimal("12500.00"), Decimal("12500.00"))
    result = engine.reconcile_case(bundle, REF)
    if expected_rule == "PAY-BEN-001":
        # Force a genuine beneficiary mismatch while keeping amount valid.
        att = bundle.raw_messages[0]
        bad = att.content.replace(
            "Alpha Capital Markets GmbH", "Totally Different Beneficiary Ltd"
        )
        bundle = bundle.model_copy(
            update={
                "raw_messages": (
                    RawAttachment(
                        filename=att.filename, format=att.format, msg_type=att.msg_type, content=bad
                    ),
                )
            }
        )
        result = engine.reconcile_case(bundle, REF)
    finding = _finding(result.findings, expected_rule)
    assert finding.status == status
    payload = finding.model_dump(mode="json")
    assert payload["reason_code"]
    assert "confidence" in payload
    assert payload["rule_id"] == expected_rule
