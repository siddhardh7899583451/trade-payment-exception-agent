"""Pure deterministic reconciliation rules for all 9 payment exception codes."""

from datetime import datetime
from decimal import Decimal

from exc_assistant.config.priority import PriorityConfig
from exc_assistant.config.tolerances import ToleranceConfig
from exc_assistant.engine.calendar import hours_to_cutoff, is_past_cutoff
from exc_assistant.engine.matching import match_outgoing_messages, match_status_reports
from exc_assistant.engine.priority import compute_priority
from exc_assistant.engine.validators import is_valid_bic, is_valid_iban, normalize_name
from exc_assistant.models.enums import (
    Category,
    ExceptionCode,
    MessageType,
    PaymentStatus,
    ScreeningStatus,
)
from exc_assistant.models.exception import EvidenceRefItem, ExceptionRecord
from exc_assistant.models.payment import PaymentInstruction, PaymentMessage
from exc_assistant.models.reference import ReferenceData


def _make_exc(
    case_id: str,
    idx: int,
    code: ExceptionCode,
    summary: str,
    eur_eq: Decimal,
    hrs_left: Decimal,
    refs: tuple[EvidenceRefItem, ...],
    detected_at: datetime,
    tol: ToleranceConfig,
    pri: PriorityConfig,
) -> ExceptionRecord:
    score, severity = compute_priority(eur_eq, hrs_left, pri)
    return ExceptionRecord(
        exception_id=f"{case_id}-PAY-{idx:02d}",
        case_id=case_id,
        category=Category.PAYMENT,
        code=code,
        severity=severity,
        priority_score=score,
        eur_equivalent=eur_eq,
        hours_to_cutoff=hrs_left,
        summary=summary,
        evidence_refs=refs,
        detected_at=detected_at,
        rules_version=tol.rules_version,
        taxonomy_version=pri.taxonomy_version,
    )


def evaluate_payment_case(
    case_id: str,
    instructions: tuple[PaymentInstruction, ...],
    messages: list[PaymentMessage],
    prior_processed_uetrs: tuple[str, ...],
    ref_data: ReferenceData,
    reference_now: datetime,
    tol: ToleranceConfig,
    pri: PriorityConfig,
) -> list[ExceptionRecord]:
    """Run all 9 payment exception checks deterministically (zero LLM)."""
    out: list[ExceptionRecord] = []
    idx = 1
    prior_set = set(prior_processed_uetrs)

    for inst in instructions:
        eur_eq = ref_data.fx_rates.convert_to_eur(inst.amount, inst.currency)
        rule = ref_data.cutoff_rules.get(inst.currency.upper())
        hrs_left = (
            hours_to_cutoff(reference_now, inst.value_date, rule)
            if rule
            else Decimal("24.00")
        )

        # 1. Sanctions hold (always escalate downstream)
        if inst.screening_status == ScreeningStatus.HOLD:
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.PAY_SANCTIONS_HOLD,
                    f"Payment {inst.instruction_id} placed on screening HOLD",
                    eur_eq, hrs_left,
                    (EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="screening_status", raw_value="HOLD"),),
                    reference_now, tol, pri,
                )
            )
            idx += 1

        # 2. Duplicate detection (against prior processed UETRs or duplicate outgoing msgs)
        outgoing = match_outgoing_messages(inst, messages)
        is_dup = inst.uetr in prior_set or len(outgoing) > 1
        if is_dup:
            dup_refs = [EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="uetr", raw_value=inst.uetr)]
            for m in outgoing:
                dup_refs.append(EvidenceRefItem(ref=f"msg:{m.msg_id}", field="uetr", raw_value=m.uetr))
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.PAY_DUPLICATE,
                    f"Duplicate payment UETR detected: {inst.uetr}",
                    eur_eq, hrs_left, tuple(dup_refs), reference_now, tol, pri,
                )
            )
            idx += 1

        # 3. Payment status report (pacs.002) rejection
        for rpt in match_status_reports(inst, messages):
            if rpt.status == PaymentStatus.RJCT:
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.PAY_REJECTED,
                        f"Payment rejected via {rpt.msg_id} (reason={rpt.reject_reason or 'UNKNOWN'})",
                        eur_eq, hrs_left,
                        (
                            EvidenceRefItem(ref=f"msg:{rpt.msg_id}", field="TxSts", raw_value="RJCT"),
                            EvidenceRefItem(ref=f"msg:{rpt.msg_id}", field="Reason", raw_value=rpt.reject_reason or ""),
                        ),
                        reference_now, tol, pri,
                    )
                )
                idx += 1

        # 4. Outgoing message checks
        for msg in outgoing:
            # 4a. Missing mandatory business fields
            missing: list[str] = []
            if not msg.creditor_name and msg.msg_type != MessageType.MT202:
                missing.append("creditor_name")
            if not msg.creditor_iban and msg.msg_type != MessageType.MT202:
                missing.append("creditor_iban")
            if not msg.creditor_bic:
                missing.append("creditor_bic")
            if not msg.charge_bearer:
                missing.append("charge_bearer")
            if not msg.purpose_code and msg.msg_type == MessageType.PACS_008:
                missing.append("purpose_code")
            if msg.amount is None or msg.currency is None:
                missing.append("amount/currency")
            if missing:
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.PAY_MISSING_FIELD,
                        f"Missing mandatory field(s) in {msg.msg_id}: {', '.join(missing)}",
                        eur_eq, hrs_left,
                        (EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="missing_fields", raw_value=",".join(missing)),),
                        reference_now, tol, pri,
                    )
                )
                idx += 1

            # 4b. Account/BIC format & checksum validation (only if field is present)
            invalid_parts: list[EvidenceRefItem] = []
            if msg.creditor_iban and not is_valid_iban(msg.creditor_iban):
                invalid_parts.append(
                    EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="creditor_iban", raw_value=msg.creditor_iban, description="IBAN length or mod-97 failed")
                )
            if msg.creditor_bic and not is_valid_bic(msg.creditor_bic):
                invalid_parts.append(
                    EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="creditor_bic", raw_value=msg.creditor_bic, description="BIC structure invalid")
                )
            if invalid_parts:
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.PAY_INVALID_ACCOUNT,
                        f"Invalid account/BIC in {msg.msg_id}",
                        eur_eq, hrs_left, tuple(invalid_parts), reference_now, tol, pri,
                    )
                )
                idx += 1

            # 4c. Amount / currency mismatch (exact Decimal)
            if msg.amount is not None and msg.currency is not None:
                amt_diff = abs(msg.amount - inst.amount)
                if amt_diff > tol.amount_minor_unit_tolerance or msg.currency.upper() != inst.currency.upper():
                    out.append(
                        _make_exc(
                            case_id, idx, ExceptionCode.PAY_AMOUNT_MISMATCH,
                            f"Amount mismatch: instruction {inst.currency} {inst.amount} vs {msg.msg_id} {msg.currency} {msg.amount}",
                            eur_eq, hrs_left,
                            (
                                EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="amount", raw_value=f"{inst.currency} {inst.amount}"),
                                EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="amount", raw_value=f"{msg.currency} {msg.amount}"),
                            ),
                            reference_now, tol, pri,
                        )
                    )
                    idx += 1

            # 4d. Charge-bearer mismatch (MT OUR/SHA/BEN already mapped to ISO DEBT/SHAR/CRED)
            if msg.charge_bearer is not None and msg.charge_bearer != inst.charge_bearer:
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.PAY_CHARGE_BEARER_MISMATCH,
                        f"Charge bearer mismatch: expected {inst.charge_bearer.value}, got {msg.charge_bearer.value}",
                        eur_eq, hrs_left,
                        (
                            EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="charge_bearer", raw_value=inst.charge_bearer.value),
                            EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="charge_bearer", raw_value=msg.charge_bearer.value),
                        ),
                        reference_now, tol, pri,
                    )
                )
                idx += 1

            # 4e. Wrong beneficiary (valid-format IBAN/BIC/name differs from instruction)
            bene_diffs: list[EvidenceRefItem] = []
            if msg.creditor_name and normalize_name(msg.creditor_name, strip_diacritics=tol.name_normalize_diacritics) != normalize_name(inst.creditor_name, strip_diacritics=tol.name_normalize_diacritics):
                bene_diffs.append(
                    EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="creditor_name", raw_value=msg.creditor_name)
                )
                bene_diffs.append(
                    EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="creditor_name", raw_value=inst.creditor_name)
                )
            if msg.creditor_iban and is_valid_iban(msg.creditor_iban) and msg.creditor_iban.replace(" ", "").upper() != inst.creditor_iban.replace(" ", "").upper():
                bene_diffs.append(
                    EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="creditor_iban", raw_value=msg.creditor_iban)
                )
                bene_diffs.append(
                    EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="creditor_iban", raw_value=inst.creditor_iban)
                )
            if msg.creditor_bic and is_valid_bic(msg.creditor_bic) and msg.creditor_bic.upper() != inst.creditor_bic.upper():
                bene_diffs.append(
                    EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="creditor_bic", raw_value=msg.creditor_bic)
                )
                bene_diffs.append(
                    EvidenceRefItem(ref=f"inst:{inst.instruction_id}", field="creditor_bic", raw_value=inst.creditor_bic)
                )
            if bene_diffs:
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.PAY_WRONG_BENEFICIARY,
                        f"Beneficiary details in {msg.msg_id} differ from instruction {inst.instruction_id}",
                        eur_eq, hrs_left, tuple(bene_diffs), reference_now, tol, pri,
                    )
                )
                idx += 1

            # 4f. Holiday-aware cut-off check (inclusive boundary passes)
            check_dt = msg.created_at or inst.created_at
            check_vd = msg.value_date or inst.value_date
            if rule and is_past_cutoff(check_dt, check_vd, rule, inclusive=tol.cutoff_inclusive):
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.PAY_CUTOFF_MISSED,
                        f"Payment {msg.msg_id} created at {check_dt.isoformat()} missed {rule.currency} cut-off for {check_vd.isoformat()}",
                        eur_eq, hrs_left,
                        (
                            EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="created_at", raw_value=check_dt.isoformat()),
                            EvidenceRefItem(ref=f"cal:{rule.currency}", field="cutoff", raw_value=f"{rule.cutoff_hour:02d}:{rule.cutoff_minute:02d} {rule.timezone_name}"),
                        ),
                        reference_now, tol, pri,
                    )
                )
                idx += 1

    return out
