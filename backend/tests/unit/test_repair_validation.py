"""Tests for M3 repair catalogue, evidence-bound value check, XSD artifacts & post-repair re-run."""

from pathlib import Path

from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.engine.repair_catalog import REPAIR_CATALOG
from exc_assistant.engine.repair_validator import validate_repair_proposal
from exc_assistant.evidence.pack_builder import build_evidence_pack
from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.llm.scripted import ScriptedLLMClient
from exc_assistant.models.enums import CaseState, RepairTemplateId, RootCauseCode
from exc_assistant.models.workflow import EvidenceBoundValue, RepairProposal, RootCauseOutput
from exc_assistant.workflow.graph import ExceptionWorkflow


def test_repair_catalog_has_7_templates() -> None:
    assert len(REPAIR_CATALOG) == 7


def test_pacs008_and_camt056_artifacts_generated_and_xsd_valid(tmp_path: Path) -> None:
    d = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=d)
    bundles, labels, ref_data, runbooks = load_dataset(d)
    by_id = {b.case_id: b for b in bundles}
    lbl_by_id = {l.case_id: l for l in labels}
    engine = ReconciliationEngine(xsd_dir=Path("data/xsd"))
    wf = ExceptionWorkflow(ScriptedLLMClient(lbl_by_id), ref_data, runbooks=runbooks)
    validator = XsdValidator(Path("data/xsd"))

    # pacs.008 repair on AC04 rejection
    b_rej = by_id["pay-rej-002"]
    run_rej = wf.run_case(b_rej, engine.reconcile_case(b_rej, ref_data))
    assert run_rej.final_state.state == CaseState.AWAITING_HUMAN
    val_rej = run_rej.final_state.validation
    assert val_rej is not None and val_rej.passed and val_rej.xsd_valid is True
    assert val_rej.artifact_xml is not None
    assert validator.validate(val_rej.artifact_xml, "pacs.008").valid

    # camt.056 recall on exact duplicate
    b_dup = by_id["pay-dup-001"]
    run_dup = wf.run_case(b_dup, engine.reconcile_case(b_dup, ref_data))
    assert run_dup.final_state.state == CaseState.AWAITING_HUMAN
    val_dup = run_dup.final_state.validation
    assert val_dup is not None and val_dup.passed and val_dup.xsd_valid is True
    assert val_dup.artifact_xml is not None
    assert validator.validate(val_dup.artifact_xml, "camt.056").valid


def test_invented_iban_value_under_real_ref_is_rejected(tmp_path: Path) -> None:
    d = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=d)
    bundles, _, ref_data, runbooks = load_dataset(d)
    b = next(x for x in bundles if x.case_id == "pay-rej-002")
    engine = ReconciliationEngine(xsd_dir=Path("data/xsd"))
    match = engine.reconcile_case(b, ref_data)
    pack = build_evidence_pack(b, match.exceptions, ref_data, runbooks=runbooks)
    real_iban_ref = next(i.ref for i in pack.items if i.field == "creditor_iban")
    rc = RootCauseOutput(
        code=RootCauseCode.BENEFICIARY_ACCOUNT_CLOSED,
        explanation="Closed account",
        evidence_refs=(real_iban_ref,),
    )
    # Real ref, but INVENTED account number!
    bad_proposal = RepairProposal(
        template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION,
        inputs={"creditor_iban": EvidenceBoundValue(value="DE99999999999999999999", source_ref=real_iban_ref)},
    )
    res = validate_repair_proposal(bad_proposal, rc, pack, b, ref_data, xsd_dir=Path("data/xsd"))
    assert not res.passed
    assert any("Invented/modified value" in e for e in res.errors)
