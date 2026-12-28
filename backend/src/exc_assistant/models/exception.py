"""Typed exception, evidence-ref, and reconciliation result models."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from exc_assistant.models.enums import Category, ExceptionCode, Severity


class EvidenceRefItem(BaseModel):
    """Stable reference pointing to an exact source record field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: str  # e.g., trade:T-1001, msg:PACS008-001, ssi:SSI-EUR-014
    field: str
    raw_value: str
    description: str = ""


class ExceptionRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    exception_id: str
    case_id: str
    category: Category
    code: ExceptionCode
    severity: Severity
    priority_score: int
    eur_equivalent: Decimal
    hours_to_cutoff: Decimal
    summary: str
    evidence_refs: tuple[EvidenceRefItem, ...] = Field(default_factory=tuple)
    detected_at: datetime
    rules_version: str = "rules-1.0.0"
    taxonomy_version: str = "taxonomy-1.0.0"


class MatchResult(BaseModel):
    """Per-case deterministic reconciliation outcome."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    category: Category
    matched: bool
    exceptions: tuple[ExceptionRecord, ...] = Field(default_factory=tuple)
    llm_required: bool = False  # Always False for clean controls

    @property
    def exception_codes(self) -> tuple[ExceptionCode, ...]:
        return tuple(sorted({e.code for e in self.exceptions}, key=lambda c: c.value))


class ReconciliationSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_cases: int
    clean_cases: int
    exception_cases: int
    total_exception_records: int
    runtime_seconds: float
    counts_by_code: dict[str, int]
    results: tuple[MatchResult, ...]
