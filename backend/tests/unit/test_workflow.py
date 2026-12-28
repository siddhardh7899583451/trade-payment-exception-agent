"""Unit tests for M2 workflow safety: clean bypass, fault modes, tool allowlist, SQLite restart."""

from pathlib import Path

import pytest
from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.llm.scripted import FaultMode, ScriptedLLMClient
from exc_assistant.models.enums import CaseState
from exc_assistant.tools.registry import ToolAccessError
from exc_assistant.workflow.checkpointer import SQLiteCheckpointer
from exc_assistant.workflow.graph import ExceptionWorkflow


def _load_fixture(tmp_path: Path):
    d = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=d)
    bundles, labels, ref_data, runbooks = load_dataset(d)
    engine = ReconciliationEngine(xsd_dir=Path("data/xsd"))
    by_id = {b.case_id: b for b in bundles}
    lbl_by_id = {l.case_id: l for l in labels}
    return by_id, lbl_by_id, ref_data, runbooks, engine


def test_clean_case_raises_if_sent_to_workflow(tmp_path: Path) -> None:
    by_id, lbl_by_id, ref_data, runbooks, engine = _load_fixture(tmp_path)
    clean_b = by_id["trd-clean-001"]
    match = engine.reconcile_case(clean_b, ref_data)
    wf = ExceptionWorkflow(ScriptedLLMClient(lbl_by_id), ref_data, runbooks=runbooks)
    with pytest.raises(ValueError, match="Clean case"):
        wf.run_case(clean_b, match)


def test_hallucinated_ref_and_invalid_json_escalate(tmp_path: Path) -> None:
    by_id, lbl_by_id, ref_data, runbooks, engine = _load_fixture(tmp_path)
    b = by_id["pay-rej-002"]
    match = engine.reconcile_case(b, ref_data)

    for fault in (FaultMode.HALLUCINATED_REF, FaultMode.INVALID_JSON_ALWAYS, FaultMode.REFUSAL):
        wf = ExceptionWorkflow(
            ScriptedLLMClient(lbl_by_id, fault_modes={b.case_id: fault}),
            ref_data,
            runbooks=runbooks,
        )
        run = wf.run_case(b, match)
        assert run.final_state.state == CaseState.ESCALATED, fault
        assert run.final_state.llm_calls_used <= 2


def test_transient_invalid_json_recovers_on_retry(tmp_path: Path) -> None:
    by_id, lbl_by_id, ref_data, runbooks, engine = _load_fixture(tmp_path)
    b = by_id["pay-rej-002"]
    match = engine.reconcile_case(b, ref_data)
    wf = ExceptionWorkflow(
        ScriptedLLMClient(lbl_by_id, fault_modes={b.case_id: FaultMode.INVALID_JSON_ONCE}),
        ref_data,
        runbooks=runbooks,
    )
    run = wf.run_case(b, match)
    assert run.final_state.state == CaseState.AWAITING_HUMAN
    assert run.final_state.llm_calls_used == 4  # 2 rc + 1 repair + 1 draft (exact cap)


def test_disallowed_template_and_invented_repair_ref_escalate(tmp_path: Path) -> None:
    by_id, lbl_by_id, ref_data, runbooks, engine = _load_fixture(tmp_path)
    b = by_id["pay-rej-002"]
    match = engine.reconcile_case(b, ref_data)
    for fault in (FaultMode.DISALLOWED_TEMPLATE, FaultMode.INVENTED_REPAIR_REF):
        wf = ExceptionWorkflow(
            ScriptedLLMClient(lbl_by_id, fault_modes={b.case_id: fault}),
            ref_data,
            runbooks=runbooks,
        )
        run = wf.run_case(b, match)
        assert run.final_state.state == CaseState.ESCALATED
        assert run.final_state.validation is not None and not run.final_state.validation.passed


def test_write_tool_blocked_during_investigation(tmp_path: Path) -> None:
    by_id, lbl_by_id, ref_data, runbooks, _ = _load_fixture(tmp_path)
    wf = ExceptionWorkflow(ScriptedLLMClient(lbl_by_id), ref_data, runbooks=runbooks)
    with pytest.raises(ToolAccessError):
        wf.tools.invoke("pay-rej-002", "classify_root_cause", "apply_repair_mock", by_id["pay-rej-002"])
    assert len(wf.tools.call_log) == 1
    assert wf.tools.call_log[0].allowed is False


def test_sqlite_checkpoint_survives_restart(tmp_path: Path) -> None:
    by_id, lbl_by_id, ref_data, runbooks, engine = _load_fixture(tmp_path)
    db_file = tmp_path / "cp.db"
    b = by_id["pay-rej-002"]
    match = engine.reconcile_case(b, ref_data)

    wf1 = ExceptionWorkflow(
        ScriptedLLMClient(lbl_by_id),
        ref_data,
        runbooks=runbooks,
        checkpointer=SQLiteCheckpointer(db_file),
    )
    run = wf1.run_case(b, match)
    assert run.final_state.state == CaseState.AWAITING_HUMAN

    # Simulate fresh process reading SQLite checkpoint
    wf2 = ExceptionWorkflow(
        ScriptedLLMClient(lbl_by_id),
        ref_data,
        runbooks=runbooks,
        checkpointer=SQLiteCheckpointer(db_file),
    )
    loaded = wf2.load_checkpoint(b.case_id)
    assert loaded is not None
    assert loaded.state == CaseState.AWAITING_HUMAN
    assert loaded.draft is not None
    assert loaded.evidence_pack is not None
    assert loaded.evidence_pack.pack_sha256 == run.final_state.evidence_pack.pack_sha256  # type: ignore[union-attr]
