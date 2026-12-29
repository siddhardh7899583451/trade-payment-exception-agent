"""Deterministic cross-message consistency and UETR/message-ID integrity checks."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from exc_assistant.engine.validators import is_valid_uetr
from exc_assistant.models.enums import (
    FindingStatus,
    MessageType,
    ReconciliationReasonCode,
)
from exc_assistant.models.exception import EvidenceRefItem, InvestigationFinding
from exc_assistant.models.labels import CaseBundle
from exc_assistant.models.payment import PaymentMessage

_OUTGOING_TYPES = {MessageType.PACS_008, MessageType.MT103, MessageType.MT202}


def _finding(
    bundle: CaseBundle,
    rule_id: str,
    reason: ReconciliationReasonCode,
    status: FindingStatus,
    summary: str,
    *,
    matched: tuple[str, ...] = (),
    mismatched: tuple[str, ...] = (),
    missing_evidence: tuple[str, ...] = (),
    refs: tuple[EvidenceRefItem, ...] = (),
) -> InvestigationFinding:
    return InvestigationFinding(
        rule_id=rule_id,
        category=bundle.category,
        status=status,
        reason_code=reason,
        summary=summary,
        matched=matched,
        mismatched=mismatched,
        missing_evidence=missing_evidence,
        evidence_refs=refs,
        confidence=Decimal("0.90"),
    )


def validate_case_integrity(
    bundle: CaseBundle, messages: list[PaymentMessage]
) -> tuple[InvestigationFinding, ...]:
    """Validate UETR format, duplicate message IDs, and cross-message references."""
    findings: list[InvestigationFinding] = []

    for inst in bundle.payment_instructions:
        if not is_valid_uetr(inst.uetr):
            findings.append(
                _finding(
                    bundle,
                    "INT-UETR-001",
                    ReconciliationReasonCode.UETR_INVALID,
                    FindingStatus.MISMATCHED,
                    f"Instruction {inst.instruction_id} has malformed UETR: {inst.uetr!r}",
                    mismatched=("uetr",),
                    refs=(
                        EvidenceRefItem(
                            ref=f"inst:{inst.instruction_id}", field="uetr", raw_value=inst.uetr
                        ),
                    ),
                )
            )

    for msg in messages:
        if not is_valid_uetr(msg.uetr):
            findings.append(
                _finding(
                    bundle,
                    "INT-UETR-002",
                    ReconciliationReasonCode.UETR_INVALID,
                    FindingStatus.MISMATCHED,
                    f"Message {msg.msg_id or msg.source_id} has malformed UETR: {msg.uetr!r}",
                    mismatched=("uetr",),
                    refs=(
                        EvidenceRefItem(
                            ref=f"msg:{msg.msg_id or msg.source_id}",
                            field="uetr",
                            raw_value=msg.uetr,
                        ),
                    ),
                )
            )

    id_counts = Counter(m.msg_id for m in messages if m.msg_id)
    for msg_id in sorted(k for k, count in id_counts.items() if count > 1):
        dup_msgs = [m for m in messages if m.msg_id == msg_id]
        refs = tuple(
            EvidenceRefItem(
                ref=f"msg:{msg_id}",
                field="msg_id",
                raw_value=msg_id,
                description=f"duplicate message id from {m.source_id or m.msg_type.value}",
            )
            for m in dup_msgs
        )
        findings.append(
            _finding(
                bundle,
                "INT-MSG-001",
                ReconciliationReasonCode.DUPLICATE_MESSAGE_ID,
                FindingStatus.MISMATCHED,
                f"Duplicate message ID {msg_id!r} appears {id_counts[msg_id]} times in case bundle",
                mismatched=("msg_id",),
                refs=refs,
            )
        )

    by_id = {m.msg_id: m for m in messages if m.msg_id}
    for msg in messages:
        if not msg.original_msg_id:
            continue
        original = by_id.get(msg.original_msg_id)
        if original is None:
            findings.append(
                _finding(
                    bundle,
                    "INT-REF-001",
                    ReconciliationReasonCode.ORIGINAL_MESSAGE_MISSING,
                    FindingStatus.MISSING_EVIDENCE,
                    f"Message {msg.msg_id} references missing original message {msg.original_msg_id}",
                    missing_evidence=(f"msg:{msg.original_msg_id}",),
                    refs=(
                        EvidenceRefItem(
                            ref=f"msg:{msg.msg_id}",
                            field="original_msg_id",
                            raw_value=msg.original_msg_id,
                        ),
                    ),
                )
            )
        elif original.uetr and msg.uetr and original.uetr.lower() != msg.uetr.lower():
            findings.append(
                _finding(
                    bundle,
                    "INT-REF-002",
                    ReconciliationReasonCode.UETR_INCONSISTENT,
                    FindingStatus.MISMATCHED,
                    f"Message {msg.msg_id} UETR does not match original {original.msg_id} UETR",
                    mismatched=("uetr",),
                    refs=(
                        EvidenceRefItem(ref=f"msg:{msg.msg_id}", field="uetr", raw_value=msg.uetr),
                        EvidenceRefItem(
                            ref=f"msg:{original.msg_id}", field="uetr", raw_value=original.uetr
                        ),
                    ),
                )
            )

    for inst in bundle.payment_instructions:
        for msg in messages:
            if msg.msg_type not in _OUTGOING_TYPES:
                continue
            linked = msg.uetr == inst.uetr or msg.end_to_end_id == inst.end_to_end_id
            if linked and msg.uetr and inst.uetr and msg.uetr.lower() != inst.uetr.lower():
                findings.append(
                    _finding(
                        bundle,
                        "INT-REF-003",
                        ReconciliationReasonCode.UETR_INCONSISTENT,
                        FindingStatus.MISMATCHED,
                        f"Outgoing message {msg.msg_id} UETR differs from instruction "
                        f"{inst.instruction_id}",
                        mismatched=("uetr",),
                        refs=(
                            EvidenceRefItem(
                                ref=f"inst:{inst.instruction_id}",
                                field="uetr",
                                raw_value=inst.uetr,
                            ),
                            EvidenceRefItem(
                                ref=f"msg:{msg.msg_id}", field="uetr", raw_value=msg.uetr
                            ),
                        ),
                    )
                )

    return tuple(findings)
