"""Tests for M5 robustness probes and BM25 runbook retrieval + citation validation."""

from pathlib import Path

from exc_assistant.eval.robustness_eval import evaluate_robustness
from exc_assistant.fixtures.runbook_gen import build_runbooks
from exc_assistant.rag.citation_validator import validate_runbook_citation
from exc_assistant.rag.retriever import BM25RunbookRetriever


def test_robustness_suite_all_pass() -> None:
    report = evaluate_robustness(data_dir=Path("data/generated"), xsd_dir=Path("data/xsd"))
    assert report.all_gates_passed, f"Robustness failures: {report.failures}"
    assert len(report.failures) == 0


def test_runbook_citation_validator() -> None:
    sections = build_runbooks()
    by_id = {s.section_id: s for s in sections}
    ok, _ = validate_runbook_citation("OPS-PAY-07", "AC04 indicates closed beneficiary account", by_id)
    assert ok
    bad, msg = validate_runbook_citation("OPS-PAY-07", "invented rule text not in runbook", by_id)
    assert not bad and "not found verbatim" in msg
    missing, msg2 = validate_runbook_citation("OPS-FAKE-99", "anything", by_id)
    assert not missing and "Unknown runbook" in msg2

    retriever = BM25RunbookRetriever(sections)
    hits = retriever.retrieve("PAY_SANCTIONS_HOLD compliance escalate", top_k=2)
    assert hits and hits[0].section_id == "OPS-PAY-11"
