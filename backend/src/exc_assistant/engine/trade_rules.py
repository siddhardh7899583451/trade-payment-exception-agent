"""Pure deterministic reconciliation rules for all 7 trade exception codes."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from exc_assistant.config.priority import PriorityConfig
from exc_assistant.config.tolerances import ToleranceConfig
from exc_assistant.engine.calendar import hours_to_cutoff
from exc_assistant.engine.matching import match_confirmations_for_trade
from exc_assistant.engine.priority import compute_priority
from exc_assistant.engine.validators import price_diff_bps
from exc_assistant.models.enums import Category, ExceptionCode
from exc_assistant.models.exception import EvidenceRefItem, ExceptionRecord
from exc_assistant.models.reference import ReferenceData, SettlementInstruction
from exc_assistant.models.trade import Confirmation, Trade


def _valid_ssis_for(
    trade: Trade, ref_data: ReferenceData
) -> list[SettlementInstruction]:
    return [
        s
        for s in ref_data.ssis
        if s.counterparty_id == trade.counterparty_id
        and s.currency.upper() == trade.currency.upper()
        and s.is_valid_on(trade.settlement_date)
    ]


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
        exception_id=f"{case_id}-TRD-{idx:02d}",
        case_id=case_id,
        category=Category.TRADE,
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


def evaluate_trade_case(
    case_id: str,
    trades: tuple[Trade, ...],
    confirmations: tuple[Confirmation, ...],
    ref_data: ReferenceData,
    reference_now: datetime,
    tol: ToleranceConfig,
    pri: PriorityConfig,
) -> list[ExceptionRecord]:
    """Run all 7 trade exception checks with exact Decimal arithmetic."""
    out: list[ExceptionRecord] = []
    idx = 1

    for trade in trades:
        eur_eq = ref_data.fx_rates.convert_to_eur(trade.notional, trade.currency)
        rule = ref_data.cutoff_rules.get(trade.currency.upper())
        hrs_left = (
            hours_to_cutoff(reference_now, trade.settlement_date, rule)
            if rule
            else Decimal("24.00")
        )
        matched = match_confirmations_for_trade(trade, confirmations)

        if not matched:
            conf_deadline = datetime.combine(
                trade.trade_date + timedelta(days=tol.confirmation_cutoff_days),
                time(tol.confirmation_cutoff_hour_utc, 0),
                tzinfo=UTC,
            )
            if reference_now.astimezone(UTC) > conf_deadline:
                out.append(
                    _make_exc(
                        case_id, idx, ExceptionCode.TRD_MISSING_CONFIRMATION,
                        f"No confirmation received for trade {trade.trade_id} past T+{tol.confirmation_cutoff_days} cut-off",
                        eur_eq, hrs_left,
                        (
                            EvidenceRefItem(
                                ref=f"trade:{trade.trade_id}",
                                field="trade_date",
                                raw_value=trade.trade_date.isoformat(),
                                description=f"Expected confirmation by {conf_deadline.isoformat()}",
                            ),
                        ),
                        reference_now, tol, pri,
                    )
                )
                idx += 1
            continue

        if len(matched) > 1:
            refs = (
                EvidenceRefItem(ref=f"trade:{trade.trade_id}", field="uti", raw_value=trade.uti),
                *[
                    EvidenceRefItem(
                        ref=f"confirm:{c.conf_id}",
                        field="received_at",
                        raw_value=c.received_at.isoformat(),
                    )
                    for c in matched
                ],
            )
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.TRD_DUPLICATE_CONFIRMATION,
                    f"Trade {trade.trade_id} received {len(matched)} confirmations",
                    eur_eq, hrs_left, refs, reference_now, tol, pri,
                )
            )
            idx += 1

        conf = matched[0]
        if trade.currency.upper() != conf.currency.upper():
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.TRD_CURRENCY_MISMATCH,
                    f"Currency mismatch: trade {trade.currency} vs confirmation {conf.currency}",
                    eur_eq, hrs_left,
                    (
                        EvidenceRefItem(ref=f"trade:{trade.trade_id}", field="currency", raw_value=trade.currency),
                        EvidenceRefItem(ref=f"confirm:{conf.conf_id}", field="currency", raw_value=conf.currency),
                    ),
                    reference_now, tol, pri,
                )
            )
            idx += 1

        bps_diff = price_diff_bps(trade.price, conf.price)
        if bps_diff > tol.price_tolerance_bps:
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.TRD_PRICE_MISMATCH,
                    f"Price mismatch: trade {trade.price} vs confirmation {conf.price} ({bps_diff:.2f} bps > {tol.price_tolerance_bps} bps)",
                    eur_eq, hrs_left,
                    (
                        EvidenceRefItem(ref=f"trade:{trade.trade_id}", field="price", raw_value=str(trade.price)),
                        EvidenceRefItem(ref=f"confirm:{conf.conf_id}", field="price", raw_value=str(conf.price)),
                    ),
                    reference_now, tol, pri,
                )
            )
            idx += 1

        if abs(trade.quantity - conf.quantity) > tol.quantity_tolerance:
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.TRD_QTY_MISMATCH,
                    f"Quantity mismatch: trade {trade.quantity} vs confirmation {conf.quantity}",
                    eur_eq, hrs_left,
                    (
                        EvidenceRefItem(ref=f"trade:{trade.trade_id}", field="quantity", raw_value=str(trade.quantity)),
                        EvidenceRefItem(ref=f"confirm:{conf.conf_id}", field="quantity", raw_value=str(conf.quantity)),
                    ),
                    reference_now, tol, pri,
                )
            )
            idx += 1

        if trade.settlement_date != conf.settlement_date:
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.TRD_SETTLEMENT_DATE_MISMATCH,
                    f"Settlement date mismatch: trade {trade.settlement_date} vs confirmation {conf.settlement_date}",
                    eur_eq, hrs_left,
                    (
                        EvidenceRefItem(ref=f"trade:{trade.trade_id}", field="settlement_date", raw_value=trade.settlement_date.isoformat()),
                        EvidenceRefItem(ref=f"confirm:{conf.conf_id}", field="settlement_date", raw_value=conf.settlement_date.isoformat()),
                    ),
                    reference_now, tol, pri,
                )
            )
            idx += 1

        valid_ssis = _valid_ssis_for(trade, ref_data)
        conf_ssi = conf.settlement_instructions
        ssi_matches = any(
            s.bic.upper() == conf_ssi.bic.upper()
            and s.account.replace(" ", "").upper() == conf_ssi.account.replace(" ", "").upper()
            for s in valid_ssis
        )
        if not ssi_matches:
            refs_list = [
                EvidenceRefItem(
                    ref=f"confirm:{conf.conf_id}",
                    field="settlement_instructions",
                    raw_value=f"{conf_ssi.bic}/{conf_ssi.account}",
                )
            ]
            for s in valid_ssis:
                refs_list.append(
                    EvidenceRefItem(
                        ref=f"ssi:{s.ssi_id}",
                        field="bic/account",
                        raw_value=f"{s.bic}/{s.account}",
                    )
                )
            if not valid_ssis:
                refs_list.append(
                    EvidenceRefItem(
                        ref=f"trade:{trade.trade_id}",
                        field="counterparty_id/currency/settlement_date",
                        raw_value=f"{trade.counterparty_id}/{trade.currency}/{trade.settlement_date.isoformat()}",
                        description="No active SSI valid on settlement date",
                    )
                )
            out.append(
                _make_exc(
                    case_id, idx, ExceptionCode.TRD_SSI_MISMATCH,
                    f"Confirmation SSI {conf_ssi.bic}/{conf_ssi.account} does not match valid reference SSI",
                    eur_eq, hrs_left, tuple(refs_list), reference_now, tol, pri,
                )
            )
            idx += 1

    return out
