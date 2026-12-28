"""Execution adapter seam — ONLY reachable after version- and hash-bound human approval."""

from __future__ import annotations

import hashlib
import os
from abc import ABC, abstractmethod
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


def _verify_execution_authorized(state: WorkflowState) -> str:
    """Enforce approval, validation, and proposal-hash binding before any adapter runs."""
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
    return current_hash


class ExecutionAdapter(ABC):
    """Abstract boundary separating mock, sandbox, and disabled-by-default production execution."""

    mode: str

    @abstractmethod
    def execute(
        self, state: WorkflowState, repo: SQLiteRepository | PostgresRepository
    ) -> tuple[ExecutionRecord, bool]:
        """Execute an approved, validated proposal idempotently. Returns (record, replayed)."""


class _RecordedSimulationAdapter(ExecutionAdapter):
    """Shared idempotent persistence for non-production simulated execution adapters."""

    status_label: str

    def execute(
        self, state: WorkflowState, repo: SQLiteRepository | PostgresRepository
    ) -> tuple[ExecutionRecord, bool]:
        current_hash = _verify_execution_authorized(state)
        assert state.decision is not None and state.repair is not None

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
            status=self.status_label,
            executed_at=datetime.now(UTC),
        )
        saved = repo.save_execution(rec)
        repo.append_event(
            state.case_id,
            "execution_recorded",
            state.decision.actor,
            {
                "execution_id": saved.execution_id,
                "idempotency_key": saved.idempotency_key,
                "status": saved.status,
                "adapter_mode": self.mode,
            },
        )
        return saved, False


class MockExecutionAdapter(_RecordedSimulationAdapter):
    """Local simulation adapter; never touches real payment rails."""

    mode = "mock"
    status_label = "APPLIED_MOCK"


class SandboxExecutionAdapter(_RecordedSimulationAdapter):
    """Sandbox simulation adapter for integration tests; never touches real payment rails."""

    mode = "sandbox"
    status_label = "SANDBOX_SIMULATED"


class ProductionExecutionAdapter(ExecutionAdapter):
    """Placeholder production adapter — disabled by default unless explicitly authorized."""

    mode = "production"

    def execute(
        self, state: WorkflowState, repo: SQLiteRepository | PostgresRepository
    ) -> tuple[ExecutionRecord, bool]:
        _verify_execution_authorized(state)
        enabled = os.getenv("EXC_ENABLE_PROD_EXECUTION", "").strip().lower() in {"1", "true", "yes"}
        if not enabled:
            raise UnauthorizedExecutionError(
                "Production execution adapter is disabled by default "
                "(set EXC_ENABLE_PROD_EXECUTION=true only with independent authorization)."
            )
        raise UnauthorizedExecutionError(
            "No live payment rail integration is configured in this portfolio build."
        )


def get_execution_adapter(mode: str | None = None) -> ExecutionAdapter:
    """Resolve the configured execution adapter (defaults to MockExecutionAdapter)."""
    selected = (mode or os.getenv("EXC_EXECUTION_MODE", "mock")).strip().lower()
    if selected == "mock":
        return MockExecutionAdapter()
    if selected == "sandbox":
        return SandboxExecutionAdapter()
    if selected == "production":
        return ProductionExecutionAdapter()
    raise ValueError(f"Unsupported execution adapter mode: '{selected}'")


def apply_repair_mock(
    state: WorkflowState, repo: SQLiteRepository | PostgresRepository
) -> tuple[ExecutionRecord, bool]:
    """Backwards-compatible helper delegating to MockExecutionAdapter."""
    return MockExecutionAdapter().execute(state, repo)
