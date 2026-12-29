"""Tests for strict ISO 20022 namespace, currency/amount precision, pacs.004, UETR, and bundle integrity."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.engine.validators import is_valid_uetr
from exc_assistant.fixtures.reference_gen import build_reference_data
from exc_assistant.fixtures.xml_templates import (
    build_camt056_xml,
    build_pacs002_xml,
    build_pacs004_xml,
    build_pacs008_xml,
)
from exc_assistant.ingest.canonicalizer import canonicalize_attachments
from exc_assistant.ingest.iso20022_parser import parse_iso20022_message
from exc_assistant.ingest.iso20022_validation import (
    Iso20022ValidationError,
    parse_strict_amount,
    validate_namespace,
)
from exc_assistant.ingest.xml_safe import parse_xml_safe
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.enums import Category, ExceptionCode, MessageType
from exc_assistant.models.labels import CaseBundle, RawAttachment
from exc_assistant.models.payment import PaymentInstruction

XSD_DIR = Path("data/xsd")
UETR = "11111111-2222-4333-a444-555555555555"


def _pacs008(amount: Decimal = Decimal("12500.00"), currency: str = "EUR") -> str:
    return build_pacs008_xml(
        msg_id="PACS008-001",
        created_at_iso="2026-10-07T10:00:00+00:00",
        end_to_end_id="E2E-001",
        uetr=UETR,
        amount=amount,
        currency=currency,
        value_date_iso="2026-10-07",
        debtor_name="Nordic Synthetic Bank AG",
        creditor_name="Alpha Capital Markets GmbH",
        creditor_iban="DE89370400440532013000",
        creditor_bic="ALPHDEFFXXX",
        charge_bearer="SHAR",
        purpose_code="TRAD",
    )


def _instruction(uetr: str = UETR) -> PaymentInstruction:
    return PaymentInstruction(
        instruction_id="PI-001",
        uetr=uetr,
        end_to_end_id="E2E-001",
        amount=Decimal("12500.00"),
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


def _bundle(attachments: tuple[RawAttachment, ...], *, uetr: str = UETR) -> CaseBundle:
    return CaseBundle(
        case_id="pay-hardening-001",
        category=Category.PAYMENT,
        reference_now=datetime(2026, 10, 7, 12, 0, tzinfo=UTC),
        payment_instructions=(_instruction(uetr=uetr),),
        raw_messages=attachments,
    )


def test_valid_pacs008_passes_namespace_and_strict_amount() -> None:
    xml = _pacs008()
    res = XsdValidator(XSD_DIR).validate(xml, "pacs.008")
    assert res.valid, res.errors
    msg = parse_iso20022_message(xml, "pacs.008")
    assert msg.amount == Decimal("12500.00")
    assert msg.currency == "EUR"


def test_malformed_namespace_rejected_by_validator_and_parser() -> None:
    validator = XsdValidator(XSD_DIR)
    # Tricky namespace that contains the expected URI as a substring must still be rejected.
    tricky = _pacs008().replace(
        'xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"',
        'xmlns="urn:evil:urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"',
    )
    res = validator.validate(tricky, "pacs.008")
    assert not res.valid
    assert any("Namespace mismatch" in e for e in res.errors)
    with pytest.raises(Iso20022ValidationError, match="Namespace mismatch"):
        parse_iso20022_message(tricky, "pacs.008")

    wrong_ns = _pacs008().replace("pacs.008.001.08", "pacs.008.001.99", 1)
    with pytest.raises(Iso20022ValidationError, match="Namespace mismatch"):
        validate_namespace(parse_xml_safe(wrong_ns), "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08")


@pytest.mark.parametrize(
    ("amount_text", "currency", "match"),
    [
        ("-10.00", "EUR", "Non-positive"),
        ("0.00", "EUR", "Non-positive"),
        ("10.005", "EUR", "Excess decimal precision"),
        ("10.00", "JPY", "Excess decimal precision"),
        ("NaN", "EUR", "Invalid decimal amount syntax"),
        ("Infinity", "EUR", "Invalid decimal amount syntax"),
        ("1e2", "EUR", "Invalid decimal amount syntax"),
        ("10.00", "ZZZ", "Unsupported ISO 4217"),
        ("10.00", "eur", "Invalid ISO 4217"),
    ],
)
def test_invalid_amount_or_currency_rejected(amount_text: str, currency: str, match: str) -> None:
    with pytest.raises(Iso20022ValidationError, match=match):
        parse_strict_amount(amount_text, currency)


def test_jpy_zero_decimal_precision_accepted() -> None:
    amount, code = parse_strict_amount("1500", "JPY")
    assert amount == Decimal("1500")
    assert code == "JPY"


def test_invalid_precision_rejected_end_to_end_through_canonicalizer() -> None:
    bad_xml = _pacs008().replace(">12500.00<", ">12500.005<")
    att = RawAttachment(filename="bad.xml", format="xml", msg_type="pacs.008", content=bad_xml)
    messages, errors = canonicalize_attachments((att,), xsd_validator=XsdValidator(XSD_DIR))
    assert messages == []
    assert len(errors) == 1
    assert "Excess decimal precision" in errors[0]

    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    result = engine.reconcile_case(_bundle((att,)), build_reference_data())
    assert not result.matched
    assert any(e.code == ExceptionCode.NEEDS_MANUAL for e in result.exceptions)
    assert any("Excess decimal precision" in e.summary for e in result.exceptions)


def test_pacs004_xsd_parse_round_trip() -> None:
    xml = build_pacs004_xml(
        msg_id="PACS004-001",
        created_at_iso="2026-10-07T11:30:00+00:00",
        return_id="RET-001",
        orgnl_msg_id="PACS008-001",
        orgnl_end_to_end_id="E2E-001",
        orgnl_uetr=UETR,
        amount=Decimal("12500.00"),
        currency="EUR",
        value_date_iso="2026-10-07",
        return_reason="AC04",
        additional_info="Account closed (synthetic return)",
        debtor_name="Nordic Synthetic Bank AG",
        creditor_name="Alpha Capital Markets GmbH",
        creditor_iban="DE89370400440532013000",
        creditor_bic="ALPHDEFFXXX",
    )
    res = XsdValidator(XSD_DIR).validate(xml, "pacs.004")
    assert res.valid, res.errors
    msg = parse_iso20022_message(xml, "pacs.004")
    assert msg.msg_type == MessageType.PACS_004
    assert msg.msg_id == "PACS004-001"
    assert msg.original_msg_id == "PACS008-001"
    assert msg.uetr == UETR
    assert msg.amount == Decimal("12500.00")
    assert msg.currency == "EUR"
    assert msg.reject_reason == "AC04"
    assert msg.value_date == date(2026, 10, 7)


def test_pacs004_rejects_bad_namespace_and_precision() -> None:
    kwargs = dict(
        msg_id="PACS004-002",
        created_at_iso="2026-10-07T11:30:00+00:00",
        return_id="RET-002",
        orgnl_msg_id="PACS008-001",
        orgnl_end_to_end_id="E2E-001",
        orgnl_uetr=UETR,
        amount=Decimal("12500.00"),
        currency="EUR",
        value_date_iso="2026-10-07",
    )
    bad_ns = build_pacs004_xml(**kwargs).replace("pacs.004.001.11", "pacs.004.001.99")
    res = XsdValidator(XSD_DIR).validate(bad_ns, "pacs.004")
    assert not res.valid
    assert any("Namespace mismatch" in e for e in res.errors)

    bad_precision = build_pacs004_xml(**kwargs).replace(">12500.00<", ">12500.009<")
    with pytest.raises(Iso20022ValidationError, match="Excess decimal precision"):
        parse_iso20022_message(bad_precision, "pacs.004")


def test_uetr_format_validation() -> None:
    assert is_valid_uetr(UETR)
    assert is_valid_uetr("BA6C34AB-56DC-4CCF-ADC9-3FA71BF90E27")
    assert not is_valid_uetr("not-a-uetr")
    assert not is_valid_uetr("11111111-2222-3333-a444-555555555555")  # not UUID version 4
    assert not is_valid_uetr("11111111-2222-4333-0444-555555555555")  # bad variant nibble
    assert not is_valid_uetr("")
    assert not is_valid_uetr(None)


def test_bad_uetr_flagged_in_engine_layer() -> None:
    bad_uetr = "not-a-valid-uetr"
    xml = _pacs008().replace(UETR, bad_uetr)
    att = RawAttachment(filename="bad-uetr.xml", format="xml", msg_type="pacs.008", content=xml)
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    result = engine.reconcile_case(_bundle((att,), uetr=bad_uetr), build_reference_data())
    assert not result.matched
    manual = [e for e in result.exceptions if e.code == ExceptionCode.NEEDS_MANUAL]
    assert any("UETR_INVALID" in e.summary for e in manual)
    reasons = {f.reason_code.value for f in result.findings}
    assert "UETR_INVALID" in reasons
    assert result.confidence == Decimal("0.90")


def test_duplicate_message_id_detected_within_bundle() -> None:
    xml = _pacs008()
    attachments = (
        RawAttachment(filename="dup-a.xml", format="xml", msg_type="pacs.008", content=xml),
        RawAttachment(filename="dup-b.xml", format="xml", msg_type="pacs.008", content=xml),
    )
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    result = engine.reconcile_case(_bundle(attachments), build_reference_data())
    assert not result.matched
    dup_findings = [
        f for f in result.findings if f.reason_code.value == "DUPLICATE_MESSAGE_ID"
    ]
    assert len(dup_findings) == 1
    assert dup_findings[0].mismatched == ("msg_id",)
    manual = [e for e in result.exceptions if e.code == ExceptionCode.NEEDS_MANUAL]
    assert any("DUPLICATE_MESSAGE_ID" in e.summary for e in manual)


def test_cross_message_consistency_flags_missing_original_and_uetr_mismatch() -> None:
    good_xml = _pacs008()
    orphan_status = build_pacs002_xml(
        msg_id="PACS002-ORPHAN",
        created_at_iso="2026-10-07T11:00:00+00:00",
        orgnl_end_to_end_id="E2E-001",
        orgnl_uetr=UETR,
        tx_status="ACCP",
        orgnl_msg_id="PACS008-DOES-NOT-EXIST",
    )
    orphan_att = RawAttachment(
        filename="orphan.xml", format="xml", msg_type="pacs.002", content=orphan_status
    )
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    res1 = engine.reconcile_case(_bundle((orphan_att,)), build_reference_data())
    assert any(f.reason_code.value == "ORIGINAL_MESSAGE_MISSING" for f in res1.findings)
    assert any(e.code == ExceptionCode.NEEDS_MANUAL for e in res1.exceptions)

    mismatched_status = build_pacs002_xml(
        msg_id="PACS002-BAD-UETR",
        created_at_iso="2026-10-07T11:00:00+00:00",
        orgnl_end_to_end_id="E2E-001",
        orgnl_uetr="11111111-2222-4333-b444-555555555555",
        tx_status="ACCP",
        orgnl_msg_id="PACS008-001",
    )
    attachments = (
        RawAttachment(filename="pacs008.xml", format="xml", msg_type="pacs.008", content=good_xml),
        RawAttachment(
            filename="mismatch.xml", format="xml", msg_type="pacs.002", content=mismatched_status
        ),
    )
    res2 = engine.reconcile_case(_bundle(attachments), build_reference_data())
    assert any(f.reason_code.value == "UETR_INCONSISTENT" for f in res2.findings)
    assert any(e.code == ExceptionCode.NEEDS_MANUAL for e in res2.exceptions)


def test_camt056_still_valid_and_clean_benchmark_dataset_has_no_integrity_findings(tmp_path: Path) -> None:
    # Sanity-check camt.056 round trip remains intact after strict validation.
    xml = build_camt056_xml(
        assignment_id="ASGN-001",
        created_at_iso="2026-10-07T11:00:00+00:00",
        cancel_id="CXL-001",
        orgnl_msg_id="PACS008-001",
        orgnl_end_to_end_id="E2E-001",
        orgnl_uetr=UETR,
        amount=Decimal("12500.00"),
        currency="EUR",
        reason_code="DUPL",
    )
    assert XsdValidator(XSD_DIR).validate(xml, "camt.056").valid

    from exc_assistant.fixtures.generator import generate_dataset, load_dataset

    gen_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=gen_dir)
    bundles, _, ref_data, _ = load_dataset(gen_dir)
    engine = ReconciliationEngine(xsd_dir=XSD_DIR)
    integrity_rules = {
        "INT-UETR-001",
        "INT-UETR-002",
        "INT-MSG-001",
        "INT-REF-001",
        "INT-REF-002",
        "INT-REF-003",
    }
    for bundle in bundles:
        result = engine.reconcile_case(bundle, ref_data)
        assert not [f for f in result.findings if f.rule_id in integrity_rules], bundle.case_id
