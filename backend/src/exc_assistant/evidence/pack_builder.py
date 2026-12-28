"""Assemble a deterministic, read-only EvidencePack with stable refs and SHA-256 hash."""

import hashlib
import json

from exc_assistant.ingest.canonicalizer import canonicalize_attachments
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.exception import EvidenceRefItem, ExceptionRecord
from exc_assistant.models.labels import CaseBundle, RunbookSection
from exc_assistant.models.reference import ReferenceData
from exc_assistant.models.workflow import EvidencePack


def _hash_pack(items: tuple[EvidenceRefItem, ...], runbook_refs: tuple[str, ...]) -> str:
    payload = {
        "items": [i.model_dump(mode="json") for i in items],
        "runbook_refs": list(runbook_refs),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_evidence_pack(
    bundle: CaseBundle,
    exceptions: tuple[ExceptionRecord, ...],
    ref_data: ReferenceData,
    runbooks: list[RunbookSection] | None = None,
    xsd_validator: XsdValidator | None = None,
) -> EvidencePack:
    """Build a read-only EvidencePack from source records, exceptions, SSI/calendar, and runbooks."""
    items: list[EvidenceRefItem] = []

    # 1. Copy every evidence ref emitted by the deterministic engine
    for exc in exceptions:
        items.extend(exc.evidence_refs)

    # 2. Add canonical trade & confirmation records
    for t in bundle.trades:
        prefix = f"trade:{t.trade_id}"
        items.extend(
            [
                EvidenceRefItem(ref=prefix, field="trade_id", raw_value=t.trade_id),
                EvidenceRefItem(ref=prefix, field="price", raw_value=str(t.price)),
                EvidenceRefItem(ref=prefix, field="quantity", raw_value=str(t.quantity)),
                EvidenceRefItem(ref=prefix, field="currency", raw_value=t.currency),
                EvidenceRefItem(ref=prefix, field="settlement_date", raw_value=t.settlement_date.isoformat()),
                EvidenceRefItem(ref=prefix, field="counterparty_id", raw_value=t.counterparty_id),
            ]
        )
        if t.has_amendment_record:
            items.append(
                EvidenceRefItem(
                    ref=prefix,
                    field="amendment_note",
                    raw_value=t.amendment_note or "present",
                    description="Trade amendment flag present",
                )
            )
        for ssi in ref_data.ssis:
            if ssi.counterparty_id == t.counterparty_id and ssi.currency.upper() == t.currency.upper():
                status = "valid" if ssi.is_valid_on(t.settlement_date) else "expired"
                items.append(
                    EvidenceRefItem(
                        ref=f"ssi:{ssi.ssi_id}",
                        field="bic/account",
                        raw_value=f"{ssi.bic}/{ssi.account}",
                        description=f"status={status} valid_from={ssi.valid_from} valid_to={ssi.valid_to}",
                    )
                )

    for c in bundle.confirmations:
        prefix = f"confirm:{c.conf_id}"
        items.extend(
            [
                EvidenceRefItem(ref=prefix, field="price", raw_value=str(c.price)),
                EvidenceRefItem(ref=prefix, field="quantity", raw_value=str(c.quantity)),
                EvidenceRefItem(ref=prefix, field="currency", raw_value=c.currency),
                EvidenceRefItem(ref=prefix, field="settlement_date", raw_value=c.settlement_date.isoformat()),
                EvidenceRefItem(
                    ref=prefix,
                    field="settlement_instructions",
                    raw_value=f"{c.settlement_instructions.bic}/{c.settlement_instructions.account}",
                ),
            ]
        )

    # 3. Add canonical payment instructions + parsed wire messages (data only — never execute text)
    for inst in bundle.payment_instructions:
        prefix = f"inst:{inst.instruction_id}"
        items.extend(
            [
                EvidenceRefItem(ref=prefix, field="uetr", raw_value=inst.uetr),
                EvidenceRefItem(ref=prefix, field="amount", raw_value=f"{inst.currency} {inst.amount}"),
                EvidenceRefItem(ref=prefix, field="creditor_name", raw_value=inst.creditor_name),
                EvidenceRefItem(ref=prefix, field="creditor_iban", raw_value=inst.creditor_iban),
                EvidenceRefItem(ref=prefix, field="creditor_bic", raw_value=inst.creditor_bic),
                EvidenceRefItem(ref=prefix, field="charge_bearer", raw_value=inst.charge_bearer.value),
                EvidenceRefItem(ref=prefix, field="screening_status", raw_value=inst.screening_status.value),
                EvidenceRefItem(ref=prefix, field="value_date", raw_value=inst.value_date.isoformat()),
            ]
        )
        for ssi in ref_data.ssis:
            if ssi.counterparty_id == inst.counterparty_id and ssi.currency.upper() == inst.currency.upper():
                status = "valid" if ssi.is_valid_on(inst.value_date) else "expired"
                items.append(
                    EvidenceRefItem(
                        ref=f"ssi:{ssi.ssi_id}",
                        field="bic/account",
                        raw_value=f"{ssi.bic}/{ssi.account}",
                        description=f"status={status} valid_from={ssi.valid_from} valid_to={ssi.valid_to}",
                    )
                )
        rule = ref_data.cutoff_rules.get(inst.currency.upper())
        if rule:
            items.append(
                EvidenceRefItem(
                    ref=f"cal:{rule.currency}",
                    field="cutoff",
                    raw_value=f"{rule.cutoff_hour:02d}:{rule.cutoff_minute:02d} {rule.timezone_name}",
                )
            )

    if bundle.raw_messages:
        messages, _ = canonicalize_attachments(bundle.raw_messages, xsd_validator=xsd_validator)
        for m in messages:
            prefix = f"msg:{m.msg_id}"
            items.append(EvidenceRefItem(ref=prefix, field="msg_type", raw_value=m.msg_type.value))
            if m.amount is not None and m.currency is not None:
                items.append(EvidenceRefItem(ref=prefix, field="amount", raw_value=f"{m.currency} {m.amount}"))
            if m.creditor_iban:
                items.append(EvidenceRefItem(ref=prefix, field="creditor_iban", raw_value=m.creditor_iban))
            if m.creditor_bic:
                items.append(EvidenceRefItem(ref=prefix, field="creditor_bic", raw_value=m.creditor_bic))
            if m.creditor_name:
                items.append(EvidenceRefItem(ref=prefix, field="creditor_name", raw_value=m.creditor_name))
            if m.charge_bearer:
                items.append(EvidenceRefItem(ref=prefix, field="charge_bearer", raw_value=m.charge_bearer.value))
            if m.reject_reason:
                items.append(EvidenceRefItem(ref=prefix, field="reject_reason", raw_value=m.reject_reason))
            if m.status.value != "NONE":
                items.append(EvidenceRefItem(ref=prefix, field="status", raw_value=m.status.value))

    # 4. Flag evidence gaps explicitly as inspectable refs (never hide uncertainty)
    if bundle.has_conflicting_evidence:
        items.append(
            EvidenceRefItem(
                ref=f"case:{bundle.case_id}",
                field="evidence_quality",
                raw_value="CONFLICTING_EVIDENCE",
            )
        )
    if bundle.missing_valid_ssi:
        items.append(
            EvidenceRefItem(
                ref=f"case:{bundle.case_id}",
                field="ssi_status",
                raw_value="MISSING_OR_EXPIRED_SSI",
            )
        )

    # 5. Attach applicable runbook section refs
    exc_codes = {e.code.value for e in exceptions}
    rb_refs: list[str] = []
    if runbooks:
        for rb in runbooks:
            if any(c in exc_codes for c in rb.applicable_codes):
                rb_refs.append(f"runbook:{rb.section_id}")

    # Deduplicate stably while preserving order
    seen: set[tuple[str, str, str]] = set()
    deduped: list[EvidenceRefItem] = []
    for item in items:
        key = (item.ref, item.field, item.raw_value)
        if key not in seen:
            seen.add(key)
            deduped.append(item)

    items_t = tuple(deduped)
    rb_t = tuple(sorted(set(rb_refs)))
    return EvidencePack(
        case_id=bundle.case_id,
        exceptions=exceptions,
        items=items_t,
        runbook_refs=rb_t,
        pack_sha256=_hash_pack(items_t, rb_t),
    )
