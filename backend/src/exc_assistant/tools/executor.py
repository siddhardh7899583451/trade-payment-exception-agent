"""Idempotent mock executor — ONLY reachable after version- and hash-bound human approval."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from exc_assistant.db.sqlite_repo import SQLiteRepository, compute_proposal_hash
from exc_assistant.models.enums import DecisionOutcome
from exc_assistant.models.workflow import ExecutionRecord, WorkflowState

if TYPE_CHECKING:
    from exc_assistant.db.postgres_repo import PostgresRepository


class UnauthorizedExecutionError(PermissionError):
    """Raised on any attempt to execute without a matching approved human decision."""


def build_idempotency_key(case_id: str, case_version: int, proposal_hash: str) -> str:
    raw = f"{case_id}:{case_version}:{proposal_hash}".encode()
    return hashlib.sha256(raw).hexdigest()[:24]


def apply_repair_mock(state: WorkflowState, repo: SQLiteRepository | PostgresRepository) -> tuple[ExecutionRecord, bool]:
    """Record a mock repair execution idempotently. Returns (record, replayed)."""
    if state.decision is None:
        raise UnauthorizedExecutionError("Execution blocked: no human decision present")
    if state.decision.outcome not in {DecisionOutcome.APPROVE, DecisionOutcome.EDIT}:
        raise UnauthorizedExecutionError(
            f"Execution blocked: decision outcome '{state.decision.outcome.value}' is not approvable"
        )
    if state.repair is None:
        raise UnauthorizedExecutionError("Execution blocked: no validated repair proposal present")
    if state.validation is None or not state.validation.passed:
        raise UnauthorizedExecutionError("Execution blocked: repair has not passed deterministic validation")

    current_hash = compute_proposal_hash(state)
    if state.decision.proposal_hash != current_hash:
        raise UnauthorizedExecutionError("Execution blocked: approval hash does not match current proposal")

    idem_key = build_idempotency_key(state.case_id, state.decision.case_version, current_hash)
    existing = repo.get_execution_by_key(idem_key)
    if existing is not None:
        return existing, True

    rec = ExecutionRecord(
        execution_id=f"exec-{idem_key[:12]}",
        case_id=state.case_id,
        case_version=state.decision.case_version,
        idempotency_key=idem_key,
        proposal_hash=current_hash,
        template_id=state.repair.template_id,
        status="APPLIED_MOCK",
        executed_at=datetime.now(UTC),
    )
    saved = repo.save_execution(rec)
    repo.append_event(
        state.case_id,
        "execution_recorded",
        state.decision.actor,
        {"execution_id": saved.execution_id, "idempotency_key": saved.idempotency_key, "status": saved.status},
    )
    return saved, False
