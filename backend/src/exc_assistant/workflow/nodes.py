"""Explicit bounded workflow node functions (no free-form ReAct loops)."""

from exc_assistant.engine.repair_validator import validate_repair_proposal
from exc_assistant.evidence.pack_builder import build_evidence_pack
from exc_assistant.evidence.ref_resolver import validate_evidence_refs
from exc_assistant.llm.client import LLMCallRecord, LLMClient, LLMOutputError
from exc_assistant.models.enums import CaseState, ExceptionCode, RootCauseCode
from exc_assistant.models.exception import ExceptionRecord
from exc_assistant.models.labels import CaseBundle, RunbookSection
from exc_assistant.models.reference import ReferenceData
from exc_assistant.models.workflow import EvidencePack, RootCauseOutput, ValidationResult, WorkflowState
from exc_assistant.tools.registry import ReadOnlyToolRegistry
from exc_assistant.workflow.allowlist import (
    ALWAYS_ESCALATE_EXCEPTIONS,
    ALWAYS_ESCALATE_ROOT_CAUSES,
)
from exc_assistant.workflow.prompts import (
    DRAFT_MESSAGE_PROMPT,
    ROOT_CAUSE_PROMPT,
    SELECT_REPAIR_PROMPT,
)


def escalate_state(state: WorkflowState, reason: str) -> WorkflowState:
    return state.model_copy(
        update={"state": CaseState.ESCALATED, "escalation_reason": reason, "version": state.version + 1}
    )


def extract_canonical_draft_fields(pack: EvidencePack) -> dict[str, str]:
    """Deterministically extract critical draft fields directly from the read-only EvidencePack.

    Prevents any LLM from echoing placeholder examples, hallucinating IDs, or dropping amounts.
    """
    canonical: dict[str, str] = {}
    for item in pack.items:
        if item.field == "trade_id" and "trade_id" not in canonical:
            canonical["trade_id"] = item.raw_value
        elif item.field == "currency" and "currency" not in canonical:
            canonical["currency"] = item.raw_value
        elif item.ref.startswith("inst:") and item.field == "amount":
            parts = item.raw_value.split(None, 1)
            if len(parts) == 2:
                if "currency" not in canonical and parts[0]:
                    canonical["currency"] = parts[0]
                if "amount" not in canonical:
                    canonical["amount"] = parts[1]
            elif "amount" not in canonical:
                canonical["amount"] = parts[0]
        elif item.field == "msg_type" and item.raw_value == "pacs.008" and "original_msg_id" not in canonical:
            if item.ref.startswith("msg:"):
                canonical["original_msg_id"] = item.ref.split("msg:", 1)[1]
    return canonical


def load_exception_node(
    state: WorkflowState,
    bundle: CaseBundle,
    exceptions: tuple[ExceptionRecord, ...],
    ref_data: ReferenceData,
    runbooks: list[RunbookSection] | None,
    tools: ReadOnlyToolRegistry,
) -> WorkflowState:
    # Read-only allowlisted lookups logged with IO hashes
    if bundle.trades:
        tools.invoke(state.case_id, "load_exception", "get_trade", bundle)
    if bundle.payment_instructions:
        tools.invoke(state.case_id, "load_exception", "get_payment_instruction", bundle)
    for exc in exceptions:
        tools.invoke(state.case_id, "load_exception", "search_runbook", bundle, code=exc.code.value)

    pack = build_evidence_pack(bundle, exceptions, ref_data, runbooks=runbooks)
    return state.model_copy(
        update={"state": CaseState.INVESTIGATING, "evidence_pack": pack, "version": state.version + 1}
    )


def classify_root_cause_node(
    state: WorkflowState,
    llm: LLMClient,
    call_log: list[LLMCallRecord],
    *,
    max_calls: int,
    max_retries: int,
) -> WorkflowState:
    pack = state.evidence_pack
    assert pack is not None

    # Safety bypass: sanctions hold / unparseable input ALWAYS escalate without repair or LLM override
    exc_codes = {e.code for e in pack.exceptions}
    if exc_codes & ALWAYS_ESCALATE_EXCEPTIONS:
        return escalate_state(state, f"Mandatory escalation exception code(s): {sorted(c.value for c in exc_codes & ALWAYS_ESCALATE_EXCEPTIONS)}")

    # Deterministic safety gate: conflicting evidence or missing/expired SSI ALWAYS escalate as UNKNOWN_NEEDS_REVIEW
    gap_items = [
        item for item in pack.items
        if (item.field == "evidence_quality" and item.raw_value == "CONFLICTING_EVIDENCE")
        or (item.field == "ssi_status" and item.raw_value == "MISSING_OR_EXPIRED_SSI")
    ]
    if gap_items:
        gap_refs = tuple(dict.fromkeys(item.ref for item in gap_items))[:3]
        gap_labels = ", ".join(dict.fromkeys(item.raw_value for item in gap_items))
        rc = RootCauseOutput(
            code=RootCauseCode.UNKNOWN_NEEDS_REVIEW,
            explanation=f"Deterministic safety gate escalated due to {gap_labels}; human review required.",
            evidence_refs=gap_refs,
        )
        updated = state.model_copy(update={"root_cause": rc, "version": state.version + 1})
        return escalate_state(updated, f"Mandatory escalation due to evidence gap: {gap_labels}")

    calls_used = state.llm_calls_used
    error_feedback: str | None = None
    attempts_allowed = 1 + max_retries

    for _ in range(attempts_allowed):
        if calls_used >= max_calls:
            return escalate_state(state.model_copy(update={"llm_calls_used": calls_used}), "LLM call budget exhausted")
        calls_used += 1
        try:
            rc, rec = llm.classify_root_cause(
                pack, ROOT_CAUSE_PROMPT.text, ROOT_CAUSE_PROMPT.version_hash, error_feedback=error_feedback
            )
            call_log.append(rec)
        except (LLMOutputError, ValueError) as exc:
            error_feedback = str(exc)
            call_log.append(
                LLMCallRecord(
                    case_id=state.case_id, node="classify_root_cause", model_id=llm.model_id,
                    prompt_version=ROOT_CAUSE_PROMPT.version_hash, attempt=calls_used,
                    succeeded=False, error=error_feedback,
                )
            )
            continue

        valid_refs, ref_errs = validate_evidence_refs(rc.evidence_refs, pack)
        if not valid_refs:
            error_feedback = "; ".join(ref_errs)
            continue

        updated = state.model_copy(
            update={"root_cause": rc, "llm_calls_used": calls_used, "version": state.version + 1}
        )
        # Escalation triggers: regulatory/screening hold, unknown/conflicting evidence, or near-duplicate UETR
        if rc.code in ALWAYS_ESCALATE_ROOT_CAUSES:
            return escalate_state(updated, f"Root cause requires escalation: {rc.code.value}")
        if {ExceptionCode.PAY_DUPLICATE, ExceptionCode.PAY_AMOUNT_MISMATCH}.issubset(exc_codes):
            return escalate_state(updated, "Near-duplicate UETR with different amount must escalate")
        return updated

    return escalate_state(
        state.model_copy(update={"llm_calls_used": calls_used}),
        f"Root-cause classification failed after bounded retries: {error_feedback}",
    )


def select_and_validate_repair_node(
    state: WorkflowState,
    bundle: CaseBundle,
    ref_data: ReferenceData,
    llm: LLMClient,
    call_log: list[LLMCallRecord],
    *,
    max_calls: int,
    max_retries: int,
    xsd_dir: str = "data/xsd",
) -> WorkflowState:
    pack, rc = state.evidence_pack, state.root_cause
    assert pack is not None and rc is not None

    calls_used = state.llm_calls_used
    error_feedback: str | None = None
    attempts_allowed = 1 + max_retries

    for _ in range(attempts_allowed):
        if calls_used >= max_calls:
            return escalate_state(state.model_copy(update={"llm_calls_used": calls_used}), "LLM call budget exhausted")
        calls_used += 1
        try:
            proposal, rec = llm.select_repair(
                pack, rc, SELECT_REPAIR_PROMPT.text, SELECT_REPAIR_PROMPT.version_hash, error_feedback=error_feedback
            )
            call_log.append(rec)
        except (LLMOutputError, ValueError) as exc:
            error_feedback = str(exc)
            continue

        validation = validate_repair_proposal(
            proposal, rc, pack, bundle, ref_data, xsd_dir=xsd_dir
        )
        if validation.passed:
            return state.model_copy(
                update={
                    "repair": proposal,
                    "validation": validation,
                    "llm_calls_used": calls_used,
                    "version": state.version + 1,
                }
            )
        error_feedback = "; ".join(validation.errors)

    return escalate_state(
        state.model_copy(
            update={
                "validation": ValidationResult(passed=False, errors=(error_feedback or "repair failed",)),
                "llm_calls_used": calls_used,
            }
        ),
        f"Repair validation failed after bounded retries: {error_feedback}",
    )


def draft_message_node(
    state: WorkflowState,
    llm: LLMClient,
    call_log: list[LLMCallRecord],
    *,
    max_calls: int,
) -> WorkflowState:
    pack, rc, repair, val = state.evidence_pack, state.root_cause, state.repair, state.validation
    assert pack is not None and rc is not None and repair is not None and val is not None

    if state.llm_calls_used >= max_calls:
        return escalate_state(state, "LLM call budget exhausted before draft")

    calls_used = state.llm_calls_used + 1
    try:
        draft, rec = llm.draft_message(
            pack, rc, repair, val, DRAFT_MESSAGE_PROMPT.text, DRAFT_MESSAGE_PROMPT.version_hash
        )
        call_log.append(rec)
    except (LLMOutputError, ValueError) as exc:
        return escalate_state(
            state.model_copy(update={"llm_calls_used": calls_used}),
            f"Draft message failed: {exc}",
        )

    # Deterministically verify and ground critical structured fields so no LLM can invent or omit IDs/amounts.
    canonical_fields = extract_canonical_draft_fields(pack)
    if canonical_fields:
        merged_fields = dict(draft.fields)
        merged_fields.update(canonical_fields)
        draft = draft.model_copy(update={"fields": merged_fields})

    # Pause at human gate — NO autonomous execution!
    return state.model_copy(
        update={
            "draft": draft,
            "state": CaseState.AWAITING_HUMAN,
            "llm_calls_used": calls_used,
            "version": state.version + 1,
        }
    )
