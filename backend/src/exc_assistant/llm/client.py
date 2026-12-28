"""LLM client contract and call-ledger record types."""

from typing import Protocol, TypeVar

from pydantic import BaseModel, ConfigDict

from exc_assistant.models.workflow import (
    DraftMessageOutput,
    EvidencePack,
    RepairProposal,
    RootCauseOutput,
    ValidationResult,
)

T = TypeVar("T", bound=BaseModel)


class LLMOutputError(ValueError):
    """Raised when an LLM returns invalid JSON, schema mismatch, or a refusal."""


class LLMCallRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    node: str
    model_id: str
    prompt_version: str
    attempt: int
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: float = 0.0
    succeeded: bool = True
    error: str | None = None


class LLMClient(Protocol):
    """Typed structured-output interface shared by Scripted and Live LLM adapters."""

    model_id: str

    def classify_root_cause(
        self, pack: EvidencePack, prompt: str, prompt_version: str, *, error_feedback: str | None = None
    ) -> tuple[RootCauseOutput, LLMCallRecord]: ...

    def select_repair(
        self,
        pack: EvidencePack,
        root_cause: RootCauseOutput,
        prompt: str,
        prompt_version: str,
        *,
        error_feedback: str | None = None,
    ) -> tuple[RepairProposal, LLMCallRecord]: ...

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
    ) -> tuple[DraftMessageOutput, LLMCallRecord]: ...
