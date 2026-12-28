"""Unit tests for the ExecutionAdapter seam and proposal-hash-bound before/after repair diffs."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from exc_assistant.db.sqlite_repo import SQLiteRepository, compute_proposal_hash
from exc_assistant.engine.repair_validator import build_repair_diff
from exc_assistant.models.enums import CaseState, DecisionOutcome, RepairTemplateId
from exc_assistant.models.exception import EvidenceRefItem
from exc_assistant.models.workflow import (
    EvidenceBoundValue,
    EvidencePack,
    HumanDecision,
    RepairProposal,
    ValidationResult,
    WorkflowState,
)
from exc_assistant.tools.executor import (
    MockExecutionAdapter,
    ProductionExecutionAdapter,
    SandboxExecutionAdapter,
    UnauthorizedExecutionError,
    get_execution_adapter,
)


def _approved_state() -> WorkflowState:
    repair = RepairProposal(
        template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION,
        inputs={
            "creditor_iban": EvidenceBoundValue(
                value="DE89370400440532013000",
                source_ref="ssi:CP-1",
            )
        },
    )
    state = WorkflowState(
        case_id="pay-adapter-001",
        state=CaseState.AWAITING_HUMAN,
        version=2,
        repair=repair,
        validation=ValidationResult(passed=True, errors=()),
    )
    prop_hash = compute_proposal_hash(state)
    decision = HumanDecision(
        actor="checker-1",
        role="checker",
        outcome=DecisionOutcome.APPROVE,
        case_version=2,
        proposal_hash=prop_hash,
        decided_at=datetime.now(UTC),
    )
    return state.model_copy(update={"decision": decision})


def test_execution_adapter_factory_and_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXC_EXECUTION_MODE", raising=False)
    assert isinstance(get_execution_adapter(), MockExecutionAdapter)
    assert isinstance(get_execution_adapter("sandbox"), SandboxExecutionAdapter)
    assert isinstance(get_execution_adapter("production"), ProductionExecutionAdapter)
    with pytest.raises(ValueError, match="Unsupported execution adapter mode"):
        get_execution_adapter("unknown")


def test_sandbox_adapter_records_sandbox_simulated_and_is_idempotent(tmp_path: Path) -> None:
    repo = SQLiteRepository(tmp_path / "test.db")
    state = _approved_state()
    rec1, replayed1 = SandboxExecutionAdapter().execute(state, repo)
    rec2, replayed2 = SandboxExecutionAdapter().execute(state, repo)
    assert not replayed1
    assert rec1.status == "SANDBOX_SIMULATED"
    assert replayed2
    assert rec2.execution_id == rec1.execution_id


def test_production_adapter_is_disabled_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXC_ENABLE_PROD_EXECUTION", raising=False)
    repo = SQLiteRepository(tmp_path / "prod.db")
    state = _approved_state()
    with pytest.raises(UnauthorizedExecutionError, match="disabled by default"):
        ProductionExecutionAdapter().execute(state, repo)


def test_build_repair_diff_returns_evidence_bound_rows() -> None:
    pack = EvidencePack(
        case_id="pay-diff-001",
        exceptions=(),
        items=(
            EvidenceRefItem(
                ref="ssi:CP-1",
                field="creditor_iban",
                raw_value="DE00000000000000000000",
            ),
        ),
        runbook_refs=(),
        pack_sha256="abc123",
    )
    repair = RepairProposal(
        template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION,
        inputs={
            "creditor_iban": EvidenceBoundValue(
                value="DE89370400440532013000",
                source_ref="ssi:CP-1",
            )
        },
    )
    rows = build_repair_diff(repair, pack)
    assert len(rows) == 1
    assert rows[0]["field"] == "creditor_iban"
    assert rows[0]["original"] == "DE00000000000000000000"
    assert rows[0]["proposed"] == "DE89370400440532013000"
    assert rows[0]["source_ref"] == "ssi:CP-1"
