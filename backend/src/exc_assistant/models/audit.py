"""Audit event and evaluation report models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CaseEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str
    case_id: str
    event_type: str
    actor: str
    payload: dict[str, Any] = Field(default_factory=dict)
    model_version: str | None = None
    prompt_version: str | None = None
    created_at: datetime
    event_hash: str | None = None
    prev_hash: str | None = None


class ChainVerifyResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str | None
    valid: bool
    checked: int
    first_broken_seq: int | None
    reason: str | None


class EvalMetricRow(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    value: str
    gate: str
    passed: bool | None  # None = report-only metric


class PerCodeStats(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    support: int
    tp: int
    fp: int
    fn: int
    precision: float
    recall: float
    f1: float


class EvalReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: str  # engine | workflow-scripted | workflow-live
    generated_at: str
    git_commit: str
    model_id: str
    rules_version: str
    taxonomy_version: str
    metrics: tuple[EvalMetricRow, ...]
    per_code: tuple[PerCodeStats, ...] = Field(default_factory=tuple)
    failures: tuple[str, ...] = Field(default_factory=tuple)
    all_gates_passed: bool
