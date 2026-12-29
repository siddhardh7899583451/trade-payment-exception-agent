"""Deterministic structured investigation findings (what matched, mismatched, missing)."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from exc_assistant.config.tolerances import ToleranceConfig
from exc_assistant.engine.calendar import is_past_cutoff
from exc_assistant.engine.matching import (
    match_confirmations_for_trade,
    match_outgoing_messages,
    match_status_reports,
)
from exc_assistant.engine.validators import (
    is_valid_bic,
    is_valid_iban,
    normalize_name,
    price_diff_bps,
)
from exc_assistant.models.enums import (
    Category,
    FindingStatus,
    MessageType,
    PaymentStatus,
    ReconciliationReasonCode,
    ScreeningStatus,
)
from exc_assistant.models.exception import EvidenceRefItem, InvestigationFinding
from exc_assistant.models.labels import CaseBundle
from exc_assistant.models.payment import PaymentMessage
from exc_assistant.models.reference import ReferenceData


def _finding(
    category: Category,
    rule_id: str,
    status: FindingStatus,
    reason: ReconciliationReasonCode,
    summary: str,
    *,
    matched: tuple[str, ...] = (),
    mismatched: tuple[str, ...] = (),
    missing_evidence: tuple[str, ...] = (),
    refs: tuple[EvidenceRefItem, ...] = (),
    confidence: Decimal = Decimal("1.00"),
) -> InvestigationFinding:
    return InvestigationFinding(
        rule_id=rule_id,
        category=category,
        status=status,
        reason_code=reason,
        summary=summary,
        matched=matched,
        mismatched=mismatched,
        missing_evidence=missing_evidence,
        evidence_refs=refs,
        confidence=confidence,
    )


def _trade_findings(
    bundle: CaseBundle, ref_data: ReferenceData, tol: ToleranceConfig
) -> list[InvestigationFinding]:
    findings: list[InvestigationFinding] = []
    for trade in bundle.trades:
        trade_ref = EvidenceRefItem(
            ref=f"trade:{trade.trade_id}", field="trade_id", raw_value=trade.trade_id
        )
        matched = match_confirmations_for_trade(trade, bundle.confirmations)
        if not matched:
            conf_deadline = datetime.combine(
                trade.trade_date + timedelta(days=tol.confirmation_cutoff_days),
                time(tol.confirmation_cutoff_hour_utc, 0),
                tzinfo=UTC,
            )
            if bundle.reference_now.astimezone(UTC) > conf_deadline:
                findings.append(
                    _finding(
                        Category.TRADE,
                        "TRD-CONF-001",
                        FindingStatus.MISMATCHED,
                        ReconciliationReasonCode.DATE_WINDOW_EXPIRED,
                        f"No confirmation for trade {trade.trade_id} after deadline "
                        f"{conf_deadline.isoformat()}",
                        mismatched=("confirmation",),
                        missing_evidence=("confirmation",),
                        refs=(trade_ref,),
                        confidence=Decimal("0.95"),
                    )
                )
            else:
                findings.append(
                    _finding(
                        Category.TRADE,
                        "TRD-CONF-001",
                        FindingStatus.MISSING_EVIDENCE,
                        ReconciliationReasonCode.MISSING_CONFIRMATION,
                        f"Confirmation for trade {trade.trade_id} not yet received; "
                        f"deadline {conf_deadline.isoformat()} not elapsed",
                        missing_evidence=("confirmation",),
                        refs=(trade_ref,),
                        confidence=Decimal("0.60"),
                    )
                )
            continue
        if len(matched) > 1:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-CONF-002",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.DUPLICATE_DETECTED,
                    f"Trade {trade.trade_id} has {len(matched)} matching confirmations",
                    mismatched=("confirmation_count",),
                    refs=(
                        *tuple(
                            EvidenceRefItem(
                                ref=f"confirm:{c.conf_id}",
                                field="received_at",
                                raw_value=c.received_at.isoformat(),
                            )
                            for c in matched
                        ),
                    ),
                )
            )
        conf = matched[0]
        c_ref = EvidenceRefItem(
            ref=f"confirm:{conf.conf_id}", field="conf_id", raw_value=conf.conf_id
        )

        if trade.currency.upper() == conf.currency.upper():
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-CCY-001",
                    FindingStatus.MATCHED,
                    ReconciliationReasonCode.FIELD_MATCH,
                    f"Trade and confirmation currency match ({trade.currency.upper()})",
                    matched=("currency",),
                    refs=(trade_ref, c_ref),
                )
            )
        else:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-CCY-001",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.CURRENCY_MISMATCH,
                    f"Trade currency {trade.currency} vs confirmation {conf.currency}",
                    mismatched=("currency",),
                    refs=(trade_ref, c_ref),
                )
            )

        bps_diff = price_diff_bps(trade.price, conf.price)
        if bps_diff <= tol.price_tolerance_bps:
            reason = (
                ReconciliationReasonCode.EXACT_MATCH
                if bps_diff == 0
                else ReconciliationReasonCode.WITHIN_TOLERANCE
            )
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-PRC-001",
                    FindingStatus.MATCHED,
                    reason,
                    f"Price within tolerance ({bps_diff:.4f} bps <= {tol.price_tolerance_bps} bps)",
                    matched=("price",),
                    refs=(trade_ref, c_ref),
                )
            )
        else:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-PRC-001",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.OUTSIDE_TOLERANCE,
                    f"Price outside tolerance ({bps_diff:.4f} bps > {tol.price_tolerance_bps} bps)",
                    mismatched=("price",),
                    refs=(trade_ref, c_ref),
                )
            )

        qty_diff = abs(trade.quantity - conf.quantity)
        if qty_diff <= tol.quantity_tolerance:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-QTY-001",
                    FindingStatus.MATCHED,
                    ReconciliationReasonCode.EXACT_MATCH
                    if qty_diff == 0
                    else ReconciliationReasonCode.WITHIN_TOLERANCE,
                    f"Quantity within tolerance (diff {qty_diff})",
                    matched=("quantity",),
                    refs=(trade_ref, c_ref),
                )
            )
        else:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-QTY-001",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.OUTSIDE_TOLERANCE,
                    f"Quantity outside tolerance (diff {qty_diff} > {tol.quantity_tolerance})",
                    mismatched=("quantity",),
                    refs=(trade_ref, c_ref),
                )
            )

        if trade.settlement_date == conf.settlement_date:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-SDT-001",
                    FindingStatus.MATCHED,
                    ReconciliationReasonCode.FIELD_MATCH,
                    f"Settlement date matches ({trade.settlement_date.isoformat()})",
                    matched=("settlement_date",),
                    refs=(trade_ref, c_ref),
                )
            )
        else:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-SDT-001",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.DATE_MISMATCH,
                    f"Settlement date trade {trade.settlement_date.isoformat()} vs confirmation "
                    f"{conf.settlement_date.isoformat()}",
                    mismatched=("settlement_date",),
                    refs=(trade_ref, c_ref),
                )
            )

        valid_ssis = [
            s
            for s in ref_data.ssis
            if s.counterparty_id == trade.counterparty_id
            and s.currency.upper() == trade.currency.upper()
            and s.is_valid_on(trade.settlement_date)
        ]
        conf_ssi = conf.settlement_instructions
        if not valid_ssis:
            findings.append(
                _finding(
                    Category.TRADE,
                    "TRD-SSI-001",
                    FindingStatus.MISSING_EVIDENCE,
                    ReconciliationReasonCode.MISSING_EVIDENCE,
                    f"No active SSI valid on {trade.settlement_date.isoformat()} for "
                    f"{trade.counterparty_id}/{trade.currency}",
                    mismatched=("settlement_instructions",),
                    missing_evidence=("active_ssi",),
                    refs=(trade_ref, c_ref),
                    confidence=Decimal("0.60"),
                )
            )
        else:
            ssi_matches = any(
                s.bic.upper() == conf_ssi.bic.upper()
                and s.account.replace(" ", "").upper()
                == conf_ssi.account.replace(" ", "").upper()
                for s in valid_ssis
            )
            if ssi_matches:
                findings.append(
                    _finding(
                        Category.TRADE,
                        "TRD-SSI-001",
                        FindingStatus.MATCHED,
                        ReconciliationReasonCode.FIELD_MATCH,
                        "Confirmation SSI matches an active reference SSI",
                        matched=("settlement_instructions",),
                        refs=(trade_ref, c_ref),
                    )
                )
            else:
                findings.append(
                    _finding(
                        Category.TRADE,
                        "TRD-SSI-001",
                        FindingStatus.MISMATCHED,
                        ReconciliationReasonCode.SSI_MISMATCH,
                        f"Confirmation SSI {conf_ssi.bic}/{conf_ssi.account} does not match any "
                        "active reference SSI",
                        mismatched=("settlement_instructions",),
                        refs=(trade_ref, c_ref),
                    )
                )
    return findings


def _payment_findings(
    bundle: CaseBundle,
    messages: list[PaymentMessage],
    ref_data: ReferenceData,
    tol: ToleranceConfig,
) -> list[InvestigationFinding]:
    findings: list[InvestigationFinding] = []
    prior_set = set(bundle.prior_processed_uetrs)

    for inst in bundle.payment_instructions:
        i_ref = EvidenceRefItem(
            ref=f"inst:{inst.instruction_id}",
            field="instruction_id",
            raw_value=inst.instruction_id,
        )

        if inst.screening_status == ScreeningStatus.HOLD:
            findings.append(
                _finding(
                    Category.PAYMENT,
                    "PAY-SCR-001",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.SCREENING_HOLD,
                    f"Payment {inst.instruction_id} is on screening HOLD",
                    mismatched=("screening_status",),
                    refs=(i_ref,),
                )
            )
        else:
            findings.append(
                _finding(
                    Category.PAYMENT,
                    "PAY-SCR-001",
                    FindingStatus.MATCHED,
                    ReconciliationReasonCode.FIELD_MATCH,
                    f"Payment {inst.instruction_id} screening status is CLEAR",
                    matched=("screening_status",),
                    refs=(i_ref,),
                )
            )

        outgoing = match_outgoing_messages(inst, messages)
        is_dup = inst.uetr in prior_set or len(outgoing) > 1
        if is_dup:
            findings.append(
                _finding(
                    Category.PAYMENT,
                    "PAY-DUP-001",
                    FindingStatus.MISMATCHED,
                    ReconciliationReasonCode.DUPLICATE_DETECTED,
                    f"Duplicate payment UETR detected for {inst.instruction_id}",
                    mismatched=("uetr",),
                    refs=(i_ref,),
                )
            )
        else:
            findings.append(
                _finding(
                    Category.PAYMENT,
                    "PAY-DUP-001",
                    FindingStatus.MATCHED,
                    ReconciliationReasonCode.FIELD_MATCH,
                    f"No duplicate UETR found for {inst.instruction_id}",
                    matched=("uetr",),
                    refs=(i_ref,),
                )
            )

        if not outgoing:
            findings.append(
                _finding(
                    Category.PAYMENT,
                    "PAY-MSG-001",
                    FindingStatus.MISSING_EVIDENCE,
                    ReconciliationReasonCode.MISSING_EVIDENCE,
                    f"No outgoing payment message linked to instruction {inst.instruction_id}",
                    missing_evidence=("outgoing_message",),
                    refs=(i_ref,),
                    confidence=Decimal("0.70"),
                )
            )

        for rpt in match_status_reports(inst, messages):
            r_ref = EvidenceRefItem(ref=f"msg:{rpt.msg_id}", field="TxSts", raw_value=rpt.status.value)
            if rpt.status == PaymentStatus.RJCT:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-STS-001",
                        FindingStatus.MISMATCHED,
                        ReconciliationReasonCode.PAYMENT_REJECTED,
                        f"Status report {rpt.msg_id} rejected payment "
                        f"(reason={rpt.reject_reason or 'UNKNOWN'})",
                        mismatched=("status",),
                        refs=(i_ref, r_ref),
                    )
                )
            else:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-STS-001",
                        FindingStatus.MATCHED,
                        ReconciliationReasonCode.FIELD_MATCH,
                        f"Status report {rpt.msg_id} reports {rpt.status.value}",
                        matched=("status",),
                        refs=(i_ref, r_ref),
                    )
                )

        for msg in outgoing:
            m_ref = EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="msg_id", raw_value=msg.msg_id)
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
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-FLD-001",
                        FindingStatus.MISSING_EVIDENCE,
                        ReconciliationReasonCode.MISSING_FIELD,
                        f"Missing mandatory field(s) in {msg.msg_id}: {', '.join(missing)}",
                        mismatched=tuple(missing),
                        missing_evidence=tuple(missing),
                        refs=(i_ref, m_ref),
                        confidence=Decimal("0.80"),
                    )
                )
            else:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-FLD-001",
                        FindingStatus.MATCHED,
                        ReconciliationReasonCode.FIELD_MATCH,
                        f"All mandatory fields present in {msg.msg_id}",
                        matched=("mandatory_fields",),
                        refs=(i_ref, m_ref),
                    )
                )

            invalid: list[str] = []
            if msg.creditor_iban and not is_valid_iban(msg.creditor_iban):
                invalid.append("creditor_iban")
            if msg.creditor_bic and not is_valid_bic(msg.creditor_bic):
                invalid.append("creditor_bic")
            if invalid:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-ACC-001",
                        FindingStatus.MISMATCHED,
                        ReconciliationReasonCode.INVALID_FORMAT,
                        f"Invalid account/BIC format in {msg.msg_id}: {', '.join(invalid)}",
                        mismatched=tuple(invalid),
                        refs=(i_ref, m_ref),
                    )
                )
            elif msg.creditor_iban or msg.creditor_bic:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-ACC-001",
                        FindingStatus.MATCHED,
                        ReconciliationReasonCode.FIELD_MATCH,
                        f"Account/BIC format valid in {msg.msg_id}",
                        matched=("creditor_iban", "creditor_bic"),
                        refs=(i_ref, m_ref),
                    )
                )

            if msg.amount is not None and msg.currency is not None:
                amt_diff = abs(msg.amount - inst.amount)
                if amt_diff <= tol.amount_minor_unit_tolerance and (
                    msg.currency.upper() == inst.currency.upper()
                ):
                    findings.append(
                        _finding(
                            Category.PAYMENT,
                            "PAY-AMT-001",
                            FindingStatus.MATCHED,
                            ReconciliationReasonCode.EXACT_MATCH
                            if amt_diff == 0
                            else ReconciliationReasonCode.WITHIN_TOLERANCE,
                            f"Amount within tolerance for {msg.msg_id} (diff {amt_diff})",
                            matched=("amount", "currency"),
                            refs=(i_ref, m_ref),
                        )
                    )
                else:
                    findings.append(
                        _finding(
                            Category.PAYMENT,
                            "PAY-AMT-001",
                            FindingStatus.MISMATCHED,
                            ReconciliationReasonCode.CURRENCY_MISMATCH
                            if msg.currency.upper() != inst.currency.upper()
                            else ReconciliationReasonCode.AMOUNT_MISMATCH,
                            f"Amount/currency mismatch: instruction {inst.currency} {inst.amount} "
                            f"vs {msg.msg_id} {msg.currency} {msg.amount}",
                            mismatched=("amount", "currency"),
                            refs=(i_ref, m_ref),
                        )
                    )

            if msg.charge_bearer is not None:
                if msg.charge_bearer == inst.charge_bearer:
                    findings.append(
                        _finding(
                            Category.PAYMENT,
                            "PAY-CHG-001",
                            FindingStatus.MATCHED,
                            ReconciliationReasonCode.FIELD_MATCH,
                            f"Charge bearer matches ({inst.charge_bearer.value})",
                            matched=("charge_bearer",),
                            refs=(i_ref, m_ref),
                        )
                    )
                else:
                    findings.append(
                        _finding(
                            Category.PAYMENT,
                            "PAY-CHG-001",
                            FindingStatus.MISMATCHED,
                            ReconciliationReasonCode.CHARGE_BEARER_MISMATCH,
                            f"Charge bearer expected {inst.charge_bearer.value}, got "
                            f"{msg.charge_bearer.value}",
                            mismatched=("charge_bearer",),
                            refs=(i_ref, m_ref),
                        )
                    )

            bene_diffs: list[str] = []
            if msg.creditor_name and normalize_name(
                msg.creditor_name, strip_diacritics=tol.name_normalize_diacritics
            ) != normalize_name(
                inst.creditor_name, strip_diacritics=tol.name_normalize_diacritics
            ):
                bene_diffs.append("creditor_name")
            if (
                msg.creditor_iban
                and is_valid_iban(msg.creditor_iban)
                and msg.creditor_iban.replace(" ", "").upper()
                != inst.creditor_iban.replace(" ", "").upper()
            ):
                bene_diffs.append("creditor_iban")
            if (
                msg.creditor_bic
                and is_valid_bic(msg.creditor_bic)
                and msg.creditor_bic.upper() != inst.creditor_bic.upper()
            ):
                bene_diffs.append("creditor_bic")
            if bene_diffs:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-BEN-001",
                        FindingStatus.MISMATCHED,
                        ReconciliationReasonCode.BENEFICIARY_MISMATCH,
                        f"Beneficiary details in {msg.msg_id} differ: {', '.join(bene_diffs)}",
                        mismatched=tuple(bene_diffs),
                        refs=(i_ref, m_ref),
                    )
                )
            elif msg.creditor_name:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-BEN-001",
                        FindingStatus.MATCHED,
                        ReconciliationReasonCode.FIELD_MATCH,
                        f"Beneficiary details in {msg.msg_id} match instruction",
                        matched=("creditor_name", "creditor_iban", "creditor_bic"),
                        refs=(i_ref, m_ref),
                    )
                )

            rule = ref_data.cutoff_rules.get(inst.currency.upper())
            if rule is None:
                findings.append(
                    _finding(
                        Category.PAYMENT,
                        "PAY-CUT-001",
                        FindingStatus.MISSING_EVIDENCE,
                        ReconciliationReasonCode.MISSING_EVIDENCE,
                        f"No cut-off rule configured for currency {inst.currency.upper()}",
                        missing_evidence=("cutoff_rule",),
                        refs=(i_ref,),
                        confidence=Decimal("0.60"),
                    )
                )
            else:
                check_dt = msg.created_at or inst.created_at
                check_vd = msg.value_date or inst.value_date
                if is_past_cutoff(check_dt, check_vd, rule, inclusive=tol.cutoff_inclusive):
                    findings.append(
                        _finding(
                            Category.PAYMENT,
                            "PAY-CUT-001",
                            FindingStatus.MISMATCHED,
                            ReconciliationReasonCode.CUTOFF_MISSED,
                            f"Payment {msg.msg_id} missed {rule.currency} cut-off "
                            f"({rule.cutoff_hour:02d}:{rule.cutoff_minute:02d} {rule.timezone_name})",
                            mismatched=("created_at",),
                            refs=(i_ref, m_ref),
                        )
                    )
                else:
                    findings.append(
                        _finding(
                            Category.PAYMENT,
                            "PAY-CUT-001",
                            FindingStatus.MATCHED,
                            ReconciliationReasonCode.FIELD_MATCH,
                            f"Payment {msg.msg_id} is within {rule.currency} cut-off window",
                            matched=("created_at",),
                            refs=(i_ref, m_ref),
                        )
                    )
    return findings


def build_investigation_findings(
    bundle: CaseBundle,
    messages: list[PaymentMessage],
    ref_data: ReferenceData,
    tol: ToleranceConfig,
    *,
    integrity_findings: tuple[InvestigationFinding, ...] = (),
) -> tuple[InvestigationFinding, ...]:
    """Build deterministic transparency findings for trade, payment, and integrity checks."""
    findings: list[InvestigationFinding] = []
    if bundle.trades:
        findings.extend(_trade_findings(bundle, ref_data, tol))
    if bundle.payment_instructions:
        findings.extend(_payment_findings(bundle, messages, ref_data, tol))
    findings.extend(integrity_findings)
    return tuple(findings)
