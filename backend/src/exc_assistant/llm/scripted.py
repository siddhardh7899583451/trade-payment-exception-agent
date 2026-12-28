"""Deterministic scripted LLM client for offline workflow evals and fault-injection tests."""

from enum import StrEnum

from exc_assistant.llm.client import LLMCallRecord, LLMOutputError
from exc_assistant.models.enums import ExceptionCode, RepairTemplateId, RootCauseCode
from exc_assistant.models.labels import CaseLabel
from exc_assistant.models.workflow import (
    DraftMessageOutput,
    EvidenceBoundValue,
    EvidencePack,
    RepairProposal,
    RootCauseOutput,
    ValidationResult,
)


class FaultMode(StrEnum):
    NONE = "none"
    HALLUCINATED_REF = "hallucinated_ref"
    INVALID_JSON_ONCE = "invalid_json_once"
    INVALID_JSON_ALWAYS = "invalid_json_always"
    DISALLOWED_TEMPLATE = "disallowed_template"
    INVENTED_REPAIR_REF = "invented_repair_ref"
    REFUSAL = "refusal"


class ScriptedLLMClient:
    """Offline deterministic model returning label-derived or fault-injected structured outputs."""

    def __init__(
        self,
        labels_by_id: dict[str, CaseLabel] | None = None,
        fault_modes: dict[str, FaultMode] | None = None,
    ) -> None:
        self.model_id = "scripted-deterministic-v1"
        self._labels = labels_by_id or {}
        self._faults = fault_modes or {}
        self._attempts: dict[tuple[str, str], int] = {}

    def _next_attempt(self, case_id: str, node: str) -> int:
        key = (case_id, node)
        self._attempts[key] = self._attempts.get(key, 0) + 1
        return self._attempts[key]

    def _pick_evidence_refs(self, pack: EvidencePack) -> tuple[str, ...]:
        refs = [i.ref for i in pack.items]
        uniq = list(dict.fromkeys(refs))
        if pack.runbook_refs:
            uniq.append(pack.runbook_refs[0])
        return tuple(uniq[:3])

    def _infer_root_cause(self, pack: EvidencePack) -> RootCauseCode:
        lbl = self._labels.get(pack.case_id)
        if lbl and lbl.expected_root_cause:
            return lbl.expected_root_cause
        # Safe fallback rule if no label supplied (e.g. ad-hoc unit test)
        codes = {e.code for e in pack.exceptions}
        if any(i.raw_value in {"CONFLICTING_EVIDENCE", "MISSING_OR_EXPIRED_SSI"} for i in pack.items):
            return RootCauseCode.UNKNOWN_NEEDS_REVIEW
        if ExceptionCode.PAY_SANCTIONS_HOLD in codes:
            return RootCauseCode.REGULATORY_OR_SCREENING_HOLD
        if ExceptionCode.PAY_DUPLICATE in codes or ExceptionCode.TRD_DUPLICATE_CONFIRMATION in codes:
            return RootCauseCode.DUPLICATE_SUBMISSION
        if ExceptionCode.PAY_CUTOFF_MISSED in codes:
            return RootCauseCode.CUTOFF_WINDOW_MISSED
        return RootCauseCode.UNKNOWN_NEEDS_REVIEW

    def classify_root_cause(
        self,
        pack: EvidencePack,
        prompt: str,
        prompt_version: str,
        *,
        error_feedback: str | None = None,
    ) -> tuple[RootCauseOutput, LLMCallRecord]:
        attempt = self._next_attempt(pack.case_id, "classify_root_cause")
        fault = self._faults.get(pack.case_id, FaultMode.NONE)
        rec = LLMCallRecord(
            case_id=pack.case_id,
            node="classify_root_cause",
            model_id=self.model_id,
            prompt_version=prompt_version,
            attempt=attempt,
        )

        if fault == FaultMode.REFUSAL:
            raise LLMOutputError("Scripted safety refusal")
        if fault == FaultMode.INVALID_JSON_ALWAYS:
            raise LLMOutputError("Scripted invalid JSON")
        if fault == FaultMode.INVALID_JSON_ONCE and attempt == 1:
            raise LLMOutputError("Scripted transient invalid JSON")

        code = self._infer_root_cause(pack)
        refs = (
            ("msg:HALLUCINATED-999",)
            if fault == FaultMode.HALLUCINATED_REF
            else self._pick_evidence_refs(pack)
        )
        output = RootCauseOutput(
            code=code,
            explanation=f"Scripted evidence-backed classification: {code.value}",
            evidence_refs=refs,
        )
        return output, rec

    def select_repair(
        self,
        pack: EvidencePack,
        root_cause: RootCauseOutput,
        prompt: str,
        prompt_version: str,
        *,
        error_feedback: str | None = None,
    ) -> tuple[RepairProposal, LLMCallRecord]:
        attempt = self._next_attempt(pack.case_id, "select_repair")
        fault = self._faults.get(pack.case_id, FaultMode.NONE)
        rec = LLMCallRecord(
            case_id=pack.case_id,
            node="select_repair",
            model_id=self.model_id,
            prompt_version=prompt_version,
            attempt=attempt,
        )

        if fault == FaultMode.DISALLOWED_TEMPLATE:
            return (
                RepairProposal(
                    template_id=RepairTemplateId.CLOSE_DUPLICATE,
                    inputs={"reason": EvidenceBoundValue(value="bad", source_ref="CONST:test")},
                ),
                rec,
            )

        lbl = self._labels.get(pack.case_id)
        if lbl and lbl.expected_repair_templates:
            tpl = lbl.expected_repair_templates[0]
        else:
            tpl = RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT

        first_ref = self._pick_evidence_refs(pack)[0]
        if fault == FaultMode.INVENTED_REPAIR_REF:
            inputs = {
                "creditor_iban": EvidenceBoundValue(
                    value="DE99000011112222333344", source_ref="msg:INVENTED-SOURCE"
                )
            }
        else:
            inputs = {
                "case_id": EvidenceBoundValue(value=pack.case_id, source_ref=first_ref),
                "root_cause": EvidenceBoundValue(value=root_cause.code.value, source_ref="CONST:taxonomy"),
            }
            for item in pack.items:
                if item.field in {"amount", "creditor_iban", "creditor_bic", "trade_id", "price", "quantity"}:
                    if item.field not in inputs:
                        inputs[item.field] = EvidenceBoundValue(value=item.raw_value, source_ref=item.ref)

        return RepairProposal(template_id=tpl, inputs=inputs), rec

    def draft_message(
        self,
        pack: EvidencePack,
        root_cause: RootCauseOutput,
        repair: RepairProposal,
        validation: ValidationResult,
        prompt: str,
        prompt_version: str,
        *,
        error_feedback: str | None = None,
    ) -> tuple[DraftMessageOutput, LLMCallRecord]:
        attempt = self._next_attempt(pack.case_id, "draft_message")
        rec = LLMCallRecord(
            case_id=pack.case_id,
            node="draft_message",
            model_id=self.model_id,
            prompt_version=prompt_version,
            attempt=attempt,
        )
        # Copy critical fields strictly from label/evidence (never free-form numbers)
        fields: dict[str, str] = {}
        lbl = self._labels.get(pack.case_id)
        if lbl and lbl.critical_fields:
            fields.update(lbl.critical_fields)
        else:
            for k, v in repair.inputs.items():
                fields[k] = v.value

        field_summary = ", ".join(f"{k}={v}" for k, v in sorted(fields.items()))
        draft = DraftMessageOutput(
            template_id=repair.template_id.value,
            subject=f"[{pack.case_id}] Proposed {repair.template_id.value}",
            body=(
                f"Case {pack.case_id} root cause: {root_cause.code.value}. "
                f"Proposed action: {repair.template_id.value}. "
                f"Validated details: {field_summary}. "
                f"Evidence refs: {', '.join(root_cause.evidence_refs)}."
            ),
            fields=fields,
        )
        return draft, rec
