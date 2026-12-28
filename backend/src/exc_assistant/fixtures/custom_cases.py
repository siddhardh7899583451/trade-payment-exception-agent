"""Manual synthetic Trade & Payment exception case definitions rendered into wire messages."""

import hashlib
import random
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from exc_assistant.engine.validators import build_valid_iban
from exc_assistant.fixtures.payment_cases import _base_inst, _pacs008_from_inst
from exc_assistant.fixtures.trade_cases import _base_trade, _matching_conf, _sev_for_trade, _ssi_for
from exc_assistant.fixtures.xml_templates import build_pacs002_xml
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.enums import (
    Category,
    ChargeBearer,
    ExceptionCode,
    RepairTemplateId,
    RootCauseCode,
    ScreeningStatus,
    Severity,
)
from exc_assistant.models.labels import CaseBundle, CaseLabel, RawAttachment
from exc_assistant.models.reference import ReferenceData

BASE_NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)

PRESETS: dict[str, dict[str, Any]] = {
    "clean-trade": {"label": "Clean trade control", "case_type": "trade", "is_clean": True, "route_note": "Clean control never enters LLM workflow (investigate -> 409)"},
    "clean-payment": {"label": "Clean payment control", "case_type": "payment", "is_clean": True, "route_note": "Clean control never enters LLM workflow (investigate -> 409)"},
    "trd-price-mismatch": {"label": "Trade price mismatch", "case_type": "trade", "is_clean": False, "code": "TRD_PRICE_MISMATCH", "root_cause": "CONFIRMATION_KEYING_ERROR", "repairs": ("REQUEST_CONFIRMATION_AMENDMENT",)},
    "trd-qty-mismatch": {"label": "Trade quantity mismatch", "case_type": "trade", "is_clean": False, "code": "TRD_QTY_MISMATCH", "root_cause": "CONFIRMATION_KEYING_ERROR", "repairs": ("REQUEST_CONFIRMATION_AMENDMENT",)},
    "trd-ssi-mismatch": {"label": "Trade SSI mismatch", "case_type": "trade", "is_clean": False, "code": "TRD_SSI_MISMATCH", "root_cause": "STALE_SSI", "repairs": ("REQUEST_CONFIRMATION_AMENDMENT",)},
    "pay-amount-mismatch": {"label": "Payment amount mismatch", "case_type": "payment", "is_clean": False, "code": "PAY_AMOUNT_MISMATCH", "root_cause": "CONFIRMATION_KEYING_ERROR", "repairs": ("RESUBMIT_CORRECTED_PAYMENT",)},
    "pay-invalid-account": {"label": "Payment invalid account (IBAN)", "case_type": "payment", "is_clean": False, "code": "PAY_INVALID_ACCOUNT", "root_cause": "INVALID_ACCOUNT_FORMAT", "repairs": ("RESUBMIT_CORRECTED_PAYMENT",)},
    "pay-sanctions-hold": {"label": "Payment sanctions hold", "case_type": "payment", "is_clean": False, "code": "PAY_SANCTIONS_HOLD", "root_cause": "REGULATORY_OR_SCREENING_HOLD", "repairs": ()},
    "pay-cutoff-missed": {"label": "Payment cutoff missed", "case_type": "payment", "is_clean": False, "code": "PAY_CUTOFF_MISSED", "root_cause": "CUTOFF_WINDOW_MISSED", "repairs": ("USE_NEXT_CUTOFF",)},
}

ScenarioName = Literal[
    "clean-trade", "clean-payment",
    "trd-price-mismatch", "trd-qty-mismatch", "trd-ssi-mismatch",
    "pay-amount-mismatch", "pay-invalid-account", "pay-sanctions-hold", "pay-cutoff-missed",
]


class ExcCustomCaseInput(BaseModel):
    """Editable fake-data form for a synthetic trade/payment exception case."""

    model_config = ConfigDict(extra="forbid")

    case_id: str | None = Field(default=None, pattern=r"^custom-exc-[a-z0-9-]{3,32}$")
    case_type: Literal["trade", "payment"] = "trade"
    scenario: ScenarioName = "clean-trade"
    label: str = Field(default="", max_length=80)

    # Trade editable fields
    trade_id: str = Field(default="T-CUSTOM-001", min_length=2, max_length=60)
    uti: str = Field(default="UTI-CUSTOM-001", min_length=2, max_length=80)
    instrument: str = Field(default="DE0007164600", max_length=40)
    side: Literal["BUY", "SELL"] = "BUY"
    quantity: str = Field(default="1000")
    price: str = Field(default="42.50")
    currency: str = Field(default="EUR", max_length=3)
    trade_date: str = Field(default="2026-10-05")
    settlement_date: str = Field(default="2026-10-07")
    counterparty_id: str = Field(default="CP-ALPHA", max_length=40)
    confirmation_price: str | None = None
    confirmation_quantity: str | None = None
    confirmation_settlement_date: str | None = None

    # Payment editable fields
    instruction_id: str = Field(default="PI-CUSTOM-001", min_length=2, max_length=60)
    amount: str = Field(default="12500.00")
    pay_currency: str = Field(default="EUR", max_length=3)
    creditor_name: str = Field(default="Alpha Capital Markets GmbH", max_length=100)
    creditor_iban: str = Field(default="DE89500105175407324931", max_length=40)
    creditor_bic: str = Field(default="ALPHDEFFXXX", max_length=40)
    charge_bearer: Literal["DEBT", "CRED", "SHAR", "SLEV"] = "SHAR"
    value_date: str = Field(default="2026-10-07")
    screening_status: Literal["CLEAR", "HOLD"] = "CLEAR"
    purpose_code: str = Field(default="TRAD", max_length=10)

    @field_validator("quantity", "price", "amount")
    @classmethod
    def _decimal_str(cls, v: str) -> str:
        Decimal(v)  # validates numeric
        return v

    @field_validator("trade_date", "settlement_date", "value_date")
    @classmethod
    def _date_str(cls, v: str) -> str:
        date.fromisoformat(v)  # validates ISO date
        return v

    @field_validator("creditor_iban")
    @classmethod
    def _clean_iban(cls, v: str) -> str:
        return v.replace(" ", "").upper()

    @field_validator("creditor_bic")
    @classmethod
    def _clean_bic(cls, v: str) -> str:
        return v.replace(" ", "").upper()

    @model_validator(mode="after")
    def _scenario_matches_type(self) -> "ExcCustomCaseInput":
        is_trade = self.scenario.startswith("trd") or self.scenario == "clean-trade"
        if is_trade and self.case_type != "trade":
            raise ValueError(f"Scenario '{self.scenario}' requires case_type='trade'")
        is_pay = self.scenario.startswith("pay") or self.scenario == "clean-payment"
        if is_pay and self.case_type != "payment":
            raise ValueError(f"Scenario '{self.scenario}' requires case_type='payment'")
        return self


def _rng_for(case_id: str) -> random.Random:
    return random.Random(int(hashlib.sha256(case_id.encode("utf-8")).hexdigest()[:8], 16))


def _parse_decimal(v: str) -> Decimal:
    return Decimal(v)


def build_custom_exc_case(
    spec: ExcCustomCaseInput, *, case_id: str, ref_data: ReferenceData,
) -> dict[str, Any]:
    """Build a deterministic CaseBundle + CaseLabel for a custom synthetic exception case."""
    preset = PRESETS[spec.scenario]
    rng = _rng_for(case_id)
    ref_now = BASE_NOW

    if spec.case_type == "trade":
        return _build_trade_case(spec, preset, case_id, rng, ref_data, ref_now)
    return _build_payment_case(spec, preset, case_id, rng, ref_data, ref_now)


def _build_trade_case(spec, preset, case_id, rng, ref_data, ref_now):
    trade = _base_trade(
        rng, spec.trade_id,
        counterparty_id=spec.counterparty_id,
        currency=spec.currency,
        settlement_date=date.fromisoformat(spec.settlement_date),
        trade_date=date.fromisoformat(spec.trade_date),
        price=_parse_decimal(spec.price),
        quantity=_parse_decimal(spec.quantity),
    )
    ssi = _ssi_for(ref_data, spec.counterparty_id, spec.currency)

    conf_kwargs = dict(
        trade=trade, ssi=ssi, conf_id=f"C-{spec.trade_id}",
        received_at=datetime(2026, 10, 6, 10, 0, tzinfo=UTC),
    )
    conf = _matching_conf(**conf_kwargs)
    if spec.confirmation_price is not None:
        conf = conf.model_copy(update={"price": _parse_decimal(spec.confirmation_price)})
    if spec.confirmation_quantity is not None:
        conf = conf.model_copy(update={"quantity": _parse_decimal(spec.confirmation_quantity)})
    if spec.confirmation_settlement_date is not None:
        conf = conf.model_copy(update={"settlement_date": date.fromisoformat(spec.confirmation_settlement_date)})

    is_clean = preset["is_clean"]
    code = preset.get("code")
    root_cause = RootCauseCode(preset["root_cause"]) if not is_clean and preset.get("root_cause") else None
    repairs = tuple(RepairTemplateId(r) for r in preset.get("repairs", ())) if not is_clean else ()
    sev = _sev_for_trade(trade, ref_data, ref_now) if not is_clean else Severity.LOW

    bundle = CaseBundle(
        case_id=case_id, category=Category.TRADE, reference_now=ref_now,
        trades=(trade,), confirmations=(conf,),
    )
    label = CaseLabel(
        case_id=case_id, category=Category.TRADE, is_clean_control=is_clean,
        expected_exception_codes=(ExceptionCode(code),) if code else (),
        expected_severity=sev,
        expected_root_cause=root_cause,
        expected_repair_templates=repairs,
        critical_fields={"trade_id": trade.trade_id, "currency": trade.currency},
        notes=preset["label"],
    )
    return {"bundle": bundle, "label": label, "raw_messages": ()}


def _build_payment_case(spec, preset, case_id, rng, ref_data, ref_now):
    creditor_iban = build_valid_iban("DE", spec.creditor_iban[-10:]) if len(spec.creditor_iban) >= 10 else spec.creditor_iban
    # Fall back to a valid DE IBAN if the supplied one fails checksum; keep supplied for mismatch presets.
    try:
        from exc_assistant.engine.validators import is_valid_iban
        if not is_valid_iban(creditor_iban):
            creditor_iban = spec.creditor_iban
    except Exception:
        pass

    inst = _base_inst(
        rng, spec.instruction_id,
        amount=_parse_decimal(spec.amount),
        currency=spec.pay_currency,
        cp_id=spec.counterparty_id,
        creditor_name=spec.creditor_name,
        creditor_iban=creditor_iban,
        creditor_bic=spec.creditor_bic,
        charge_bearer=ChargeBearer(spec.charge_bearer),
        value_date=date.fromisoformat(spec.value_date),
        created_at=datetime(2026, 10, 7, 10, 0, tzinfo=UTC),
        screening_status=ScreeningStatus(spec.screening_status),
    )

    atts = []
    msg_id = f"PACS008-{spec.instruction_id}"
    pacs008 = _pacs008_from_inst(inst, msg_id)
    atts.append(pacs008)
    sts = build_pacs002_xml(
        msg_id=f"PACS002-{spec.instruction_id}", created_at_iso=inst.created_at.isoformat(),
        orgnl_end_to_end_id=inst.end_to_end_id, orgnl_uetr=inst.uetr,
        tx_status="ACCP", orgnl_msg_id=msg_id,
    )
    atts.append(RawAttachment(filename=f"PACS002-{spec.instruction_id}.xml", format="xml", msg_type="pacs.002", content=sts))

    is_clean = preset["is_clean"]
    code = preset.get("code")
    root_cause = RootCauseCode(preset["root_cause"]) if not is_clean and preset.get("root_cause") else None
    repairs = tuple(RepairTemplateId(r) for r in preset.get("repairs", ())) if not is_clean else ()
    sev = Severity.LOW  # payment severity computed in engine; keep simple

    # Apply scenario-specific mutations to produce the declared exception code
    if not is_clean:
        if code == ExceptionCode.PAY_INVALID_ACCOUNT:
            inst = inst.model_copy(update={"creditor_iban": "DE00370400440532013000"})
            atts[0] = _pacs008_from_inst(inst, msg_id, creditor_iban="DE00370400440532013000")
        elif code == ExceptionCode.PAY_AMOUNT_MISMATCH:
            atts[0] = _pacs008_from_inst(inst, msg_id, amount=inst.amount + Decimal("150.00"))
        elif code == ExceptionCode.PAY_SANCTIONS_HOLD:
            inst = inst.model_copy(update={"screening_status": ScreeningStatus.HOLD})
        elif code == ExceptionCode.PAY_CUTOFF_MISSED:
            inst = inst.model_copy(update={
                "value_date": date(2026, 10, 3),
                "created_at": datetime(2026, 10, 6, 15, 5, tzinfo=UTC),
            })
            atts[0] = _pacs008_from_inst(inst, msg_id, created_at_iso=inst.created_at.isoformat())

    bundle = CaseBundle(
        case_id=case_id, category=Category.PAYMENT, reference_now=ref_now,
        payment_instructions=(inst,), raw_messages=tuple(atts),
    )
    label = CaseLabel(
        case_id=case_id, category=Category.PAYMENT, is_clean_control=is_clean,
        expected_exception_codes=(ExceptionCode(code),) if code else (),
        expected_severity=sev,
        expected_root_cause=root_cause,
        expected_repair_templates=repairs,
        critical_fields={"amount": f"{inst.amount:.2f}", "currency": inst.currency, "original_msg_id": msg_id},
        notes=preset["label"],
    )
    return {"bundle": bundle, "label": label, "raw_messages": tuple(atts)}


def validate_custom_case(result: dict[str, Any], xsd_dir: Path | str) -> list[str]:
    """Validate generated ISO 20022 XML against subset XSDs. Returns list of error messages."""
    errors: list[str] = []
    validator = XsdValidator(xsd_dir)
    for att in result.get("raw_messages", ()):
        if att.format == "xml" and att.msg_type in {"pacs.008", "pacs.002", "camt.056"}:
            res = validator.validate(att.content, att.msg_type)
            if not res.valid:
                errors.append(f"{att.filename}: {res.errors}")
    return errors
