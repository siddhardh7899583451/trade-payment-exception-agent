"""Typed workflow contracts connecting M2–M4 (Evidence -> LLM -> Validator -> HITL -> Executor)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from exc_assistant.models.enums import (
    CaseState,
    DecisionOutcome,
    RepairTemplateId,
    RootCauseCode,
)
from exc_assistant.models.exception import EvidenceRefItem, ExceptionRecord


class EvidencePack(BaseModel):
    """Read-only snapshot assembled before any LLM call."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    exceptions: tuple[ExceptionRecord, ...]
    items: tuple[EvidenceRefItem, ...]
    runbook_refs: tuple[str, ...] = Field(default_factory=tuple)
    pack_sha256: str = ""

    @property
    def valid_refs(self) -> frozenset[str]:
        return frozenset(i.ref for i in self.items) | frozenset(self.runbook_refs)


class RootCauseOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: RootCauseCode
    explanation: str
    evidence_refs: tuple[str, ...]


class EvidenceBoundValue(BaseModel):
    """Every repair input MUST trace back to an evidence ref or declared constant."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    value: str
    source_ref: str


class RepairProposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    template_id: RepairTemplateId
    inputs: dict[str, EvidenceBoundValue]


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    passed: bool
    errors: tuple[str, ...] = Field(default_factory=tuple)
    artifact_xml: str | None = None
    xsd_valid: bool | None = None


class DraftMessageOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    template_id: str
    subject: str
    body: str
    fields: dict[str, str]


class HumanDecision(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    actor: str
    role: str  # maker | checker
    outcome: DecisionOutcome
    case_version: int
    proposal_hash: str
    edited_draft: str | None = None
    note: str = ""
    decided_at: datetime


class ExecutionRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str
    case_id: str
    case_version: int
    idempotency_key: str
    proposal_hash: str
    template_id: RepairTemplateId
    status: str  # APPLIED_MOCK
    executed_at: datetime


class WorkflowState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    state: CaseState = CaseState.OPEN
    version: int = 1
    llm_calls_used: int = 0
    evidence_pack: EvidencePack | None = None
    root_cause: RootCauseOutput | None = None
    repair: RepairProposal | None = None
    validation: ValidationResult | None = None
    draft: DraftMessageOutput | None = None
    decision: HumanDecision | None = None
    execution: ExecutionRecord | None = None
    escalation_reason: str | None = None
