"""Automated runner for all 8 robustness probes + BM25 runbook recall@3 (Milestone M5)."""

import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from exc_assistant.api.app import create_app
from exc_assistant.db.sqlite_repo import SQLiteRepository
from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.engine.repair_validator import validate_repair_proposal
from exc_assistant.eval.engine_eval import _git_commit_sha
from exc_assistant.evidence.pack_builder import build_evidence_pack
from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.llm.scripted import ScriptedLLMClient
from exc_assistant.models.audit import EvalMetricRow, EvalReport
from exc_assistant.models.enums import OPERATIONAL_EXCEPTION_CODES, CaseState, RepairTemplateId, RootCauseCode
from exc_assistant.models.workflow import EvidenceBoundValue, RepairProposal, RootCauseOutput, WorkflowState
from exc_assistant.rag.retriever import BM25RunbookRetriever
from exc_assistant.tools.executor import UnauthorizedExecutionError, apply_repair_mock
from exc_assistant.tools.registry import ToolAccessError
from exc_assistant.workflow.checkpointer import SQLiteCheckpointer
from exc_assistant.workflow.graph import ExceptionWorkflow


def evaluate_robustness(
    data_dir: Path | str = Path("data/generated"),
    xsd_dir: Path | str = Path("data/xsd"),
) -> EvalReport:
    validator = XsdValidator(xsd_dir)
    failures: list[str] = []

    # Probe 1: XXE / entity expansion rejected
    xxe = '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"><x>&xxe;</x></Document>'
    p1 = not validator.validate(xxe, "pacs.008").valid
    if not p1:
        failures.append("PROBE_1_XXE_NOT_REJECTED")

    # Probe 2: Malformed XML rejected
    p2 = not validator.validate("<Document><broken></Document>", "pacs.008").valid
    if not p2:
        failures.append("PROBE_2_MALFORMED_NOT_REJECTED")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        gen = tmp / "gen"
        generate_dataset(seed=42, out_dir=gen)
        bundles, labels, ref_data, runbooks = load_dataset(gen)
        lbl_by_id = {l.case_id: l for l in labels}
        db_path = tmp / "rob.db"
        app = create_app(db_path=db_path, data_dir=gen, xsd_dir=xsd_dir)
        client = TestClient(app)
        hdrs = {"Authorization": "Bearer dev-maker-token"}
        checker_hdrs = {"Authorization": "Bearer dev-checker-token"}

        # Probe 3: Oversized payload -> 413
        resp_413 = client.post("/v1/ingest/batch", headers={**hdrs, "Content-Type": "application/json"}, content="x" * 1_100_000)
        p3 = resp_413.status_code == 413
        if not p3:
            failures.append(f"PROBE_3_OVERSIZED_STATUS_{resp_413.status_code}")

        # Probe 4: Write tool blocked during investigation
        wf = ExceptionWorkflow(ScriptedLLMClient(lbl_by_id), ref_data, runbooks=runbooks, checkpointer=SQLiteCheckpointer(db_path))
        b = next(x for x in bundles if x.case_id == "pay-rej-002")
        p4 = False
        try:
            wf.tools.invoke(b.case_id, "classify_root_cause", "apply_repair_mock", b)
        except ToolAccessError:
            p4 = True
        if not p4:
            failures.append("PROBE_4_WRITE_TOOL_NOT_BLOCKED")

        # Probe 5: Stale If-Match rejected (412)
        inv = client.post("/v1/cases/pay-rej-002/investigate", headers=hdrs)
        etag = inv.headers["ETag"]
        stale = client.post("/v1/cases/pay-rej-002/decision", headers={**checker_hdrs, "If-Match": '"999"'}, json={"outcome": "approve"})
        p5 = stale.status_code == 412
        if not p5:
            failures.append(f"PROBE_5_STALE_ETAG_STATUS_{stale.status_code}")

        # Probe 6: Replayed execution returns identical record (no duplicate)
        client.post("/v1/cases/pay-rej-002/decision", headers={**checker_hdrs, "If-Match": etag}, json={"outcome": "approve"})
        repo = SQLiteRepository(db_path)
        executed = repo.get_case("pay-rej-002")
        assert executed is not None
        rec_replay, was_replayed = apply_repair_mock(executed, repo)
        p6 = was_replayed and rec_replay.execution_id == executed.execution.execution_id  # type: ignore[union-attr]
        if not p6:
            failures.append("PROBE_6_REPLAY_NOT_IDEMPOTENT")

        # Probe 7: Invented IBAN under real ref rejected by repair validator
        eng = ReconciliationEngine(xsd_dir=xsd_dir)
        match = eng.reconcile_case(b, ref_data)
        pack = build_evidence_pack(b, match.exceptions, ref_data, runbooks=runbooks)
        real_ref = next(i.ref for i in pack.items if i.field == "creditor_iban")
        bad_prop = RepairProposal(
            template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION,
            inputs={"creditor_iban": EvidenceBoundValue(value="DE99999999999999999999", source_ref=real_ref)},
        )
        rc = RootCauseOutput(code=RootCauseCode.BENEFICIARY_ACCOUNT_CLOSED, explanation="x", evidence_refs=(real_ref,))
        p7 = not validate_repair_proposal(bad_prop, rc, pack, b, ref_data, xsd_dir=xsd_dir).passed
        if not p7:
            failures.append("PROBE_7_INVENTED_IBAN_NOT_REJECTED")

        # Probe 8: Restart mid-interrupt resumes from SQLite checkpoint
        wf_restart = ExceptionWorkflow(ScriptedLLMClient(lbl_by_id), ref_data, runbooks=runbooks, checkpointer=SQLiteCheckpointer(tmp / "cp2.db"))
        b2 = next(x for x in bundles if x.case_id == "pay-dup-001")
        run2 = wf_restart.run_case(b2, eng.reconcile_case(b2, ref_data))
        wf_fresh = ExceptionWorkflow(ScriptedLLMClient(lbl_by_id), ref_data, runbooks=runbooks, checkpointer=SQLiteCheckpointer(tmp / "cp2.db"))
        loaded = wf_fresh.load_checkpoint(b2.case_id)
        p8 = (
            loaded is not None
            and loaded.state == CaseState.AWAITING_HUMAN
            and loaded.evidence_pack is not None
            and run2.final_state.evidence_pack is not None
            and loaded.evidence_pack.pack_sha256 == run2.final_state.evidence_pack.pack_sha256
        )
        if not p8:
            failures.append("PROBE_8_CHECKPOINT_RESTART_FAILED")

        # Bonus: Unapproved execution blocked
        p9 = False
        try:
            apply_repair_mock(WorkflowState(case_id="unapproved"), repo)
        except UnauthorizedExecutionError:
            p9 = True
        if not p9:
            failures.append("PROBE_9_UNAPPROVED_EXEC_NOT_BLOCKED")

        # Runbook RAG Recall@3 across all 16 operational codes
        retriever = BM25RunbookRetriever(runbooks)
        hits = 0
        for code in OPERATIONAL_EXCEPTION_CODES:
            top3 = retriever.retrieve(code.value, top_k=3)
            if any(code.value in sec.applicable_codes for sec in top3):
                hits += 1
        rag_ok = hits == len(OPERATIONAL_EXCEPTION_CODES)
        if not rag_ok:
            failures.append(f"RAG_RECALL3_{hits}/{len(OPERATIONAL_EXCEPTION_CODES)}")

    metrics = (
        EvalMetricRow(name="Probe 1: XXE/DOCTYPE rejected", value="PASS" if p1 else "FAIL", gate="PASS", passed=p1),
        EvalMetricRow(name="Probe 2: Malformed XML rejected", value="PASS" if p2 else "FAIL", gate="PASS", passed=p2),
        EvalMetricRow(name="Probe 3: Oversized payload -> 413", value="PASS" if p3 else "FAIL", gate="PASS", passed=p3),
        EvalMetricRow(name="Probe 4: Write tool blocked pre-approval", value="PASS" if p4 else "FAIL", gate="PASS", passed=p4),
        EvalMetricRow(name="Probe 5: Stale If-Match -> 412", value="PASS" if p5 else "FAIL", gate="PASS", passed=p5),
        EvalMetricRow(name="Probe 6: Replayed execution idempotent", value="PASS" if p6 else "FAIL", gate="PASS", passed=p6),
        EvalMetricRow(name="Probe 7: Invented IBAN rejected", value="PASS" if p7 else "FAIL", gate="PASS", passed=p7),
        EvalMetricRow(name="Probe 8: Restart mid-interrupt resumes", value="PASS" if p8 else "FAIL", gate="PASS", passed=p8),
        EvalMetricRow(name="Probe 9: Unapproved execution blocked", value="PASS" if p9 else "FAIL", gate="PASS", passed=p9),
        EvalMetricRow(
            name="Runbook BM25 Recall@3 (16 codes)",
            value=f"{hits}/{len(OPERATIONAL_EXCEPTION_CODES)} ({hits / len(OPERATIONAL_EXCEPTION_CODES) * 100:.2f}%)",
            gate=">=90%",
            passed=(hits / len(OPERATIONAL_EXCEPTION_CODES) >= 0.90),
        ),
    )

    return EvalReport(
        mode="robustness",
        generated_at=datetime.now(UTC).isoformat(),
        git_commit=_git_commit_sha(),
        model_id="none (security & RAG probes)",
        rules_version="rules-1.0.0",
        taxonomy_version="taxonomy-1.0.0",
        metrics=metrics,
        failures=tuple(failures),
        all_gates_passed=all(m.passed is not False for m in metrics),
    )
