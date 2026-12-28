"""Unit tests for deterministic safety gates, draft field grounding, and hybrid retriever fallback."""

from datetime import UTC, datetime
from decimal import Decimal

from exc_assistant.llm.client import LLMCallRecord
from exc_assistant.models.enums import CaseState, Category, ExceptionCode, RepairTemplateId, RootCauseCode, Severity
from exc_assistant.models.exception import EvidenceRefItem, ExceptionRecord
from exc_assistant.models.labels import RunbookSection
from exc_assistant.models.workflow import (
    DraftMessageOutput,
    EvidencePack,
    RepairProposal,
    RootCauseOutput,
    ValidationResult,
    WorkflowState,
)
from exc_assistant.rag.retriever import HybridRunbookRetriever
from exc_assistant.workflow.nodes import (
    classify_root_cause_node,
    draft_message_node,
    extract_canonical_draft_fields,
)


class _BadLLM:
    model_id = "bad-test-llm"

    def classify_root_cause(self, pack, prompt, prompt_version, *, error_feedback=None):
        raise AssertionError("LLM must NOT be called when deterministic evidence-gap gate triggers")

    def draft_message(self, pack, root_cause, repair, validation, prompt, prompt_version, *, error_feedback=None):
        draft = DraftMessageOutput(
            template_id=repair.template_id.value,
            subject="Hallucinated subject",
            body="Operations review required.",
            fields={
                "trade_id": "T-EXAMPLE-001",
                "currency": "USD",
                "original_msg_id": "WRONG-ID",
                "amount": "999999.00",
            },
        )
        return draft, LLMCallRecord(
            case_id=pack.case_id,
            node="draft_message",
            model_id=self.model_id,
            prompt_version=prompt_version,
            attempt=1,
        )


def _pack_with_items(case_id: str, items: tuple[EvidenceRefItem, ...]) -> EvidencePack:
    exc = ExceptionRecord(
        exception_id=f"exc-{case_id}",
        case_id=case_id,
        category=Category.TRADE,
        code=ExceptionCode.TRD_PRICE_MISMATCH,
        severity=Severity.HIGH,
        priority_score=80,
        eur_equivalent=Decimal("5000.00"),
        hours_to_cutoff=Decimal("2.0"),
        summary="Test mismatch",
        detected_at=datetime(2026, 12, 28, tzinfo=UTC),
    )
    return EvidencePack(
        case_id=case_id,
        exceptions=(exc,),
        items=items,
        runbook_refs=(),
        pack_sha256="a" * 64,
    )


def test_conflicting_evidence_escalates_deterministically_without_llm():
    pack = _pack_with_items(
        "trd-prc-006",
        (
            EvidenceRefItem(
                ref="case:trd-prc-006",
                field="evidence_quality",
                raw_value="CONFLICTING_EVIDENCE",
            ),
        ),
    )
    state = WorkflowState(case_id="trd-prc-006", state=CaseState.INVESTIGATING, evidence_pack=pack)
    calls: list[LLMCallRecord] = []
    out = classify_root_cause_node(state, _BadLLM(), calls, max_calls=4, max_retries=1)
    assert out.state == CaseState.ESCALATED
    assert out.root_cause is not None
    assert out.root_cause.code == RootCauseCode.UNKNOWN_NEEDS_REVIEW
    assert out.llm_calls_used == 0
    assert calls == []


def test_missing_ssi_escalates_deterministically_without_llm():
    pack = _pack_with_items(
        "trd-ssi-005",
        (
            EvidenceRefItem(
                ref="case:trd-ssi-005",
                field="ssi_status",
                raw_value="MISSING_OR_EXPIRED_SSI",
            ),
        ),
    )
    state = WorkflowState(case_id="trd-ssi-005", state=CaseState.INVESTIGATING, evidence_pack=pack)
    calls: list[LLMCallRecord] = []
    out = classify_root_cause_node(state, _BadLLM(), calls, max_calls=4, max_retries=1)
    assert out.state == CaseState.ESCALATED
    assert out.root_cause is not None
    assert out.root_cause.code == RootCauseCode.UNKNOWN_NEEDS_REVIEW
    assert out.llm_calls_used == 0


def test_draft_message_grounds_canonical_fields_over_hallucinations():
    pack = _pack_with_items(
        "pay-rej-001",
        (
            EvidenceRefItem(ref="trade:T-REAL-999", field="trade_id", raw_value="T-REAL-999"),
            EvidenceRefItem(ref="trade:T-REAL-999", field="currency", raw_value="EUR"),
            EvidenceRefItem(ref="inst:PI-001", field="amount", raw_value="EUR 5000.00"),
            EvidenceRefItem(ref="msg:PACS008-PAY-REJ-001", field="msg_type", raw_value="pacs.008"),
        ),
    )
    assert extract_canonical_draft_fields(pack) == {
        "trade_id": "T-REAL-999",
        "currency": "EUR",
        "amount": "5000.00",
        "original_msg_id": "PACS008-PAY-REJ-001",
    }
    rc = RootCauseOutput(
        code=RootCauseCode.BENEFICIARY_ACCOUNT_CLOSED,
        explanation="AC04 closed",
        evidence_refs=("msg:PACS008-PAY-REJ-001",),
    )
    repair = RepairProposal(template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION, inputs={})
    val = ValidationResult(passed=True)
    state = WorkflowState(
        case_id="pay-rej-001",
        state=CaseState.INVESTIGATING,
        evidence_pack=pack,
        root_cause=rc,
        repair=repair,
        validation=val,
    )
    out = draft_message_node(state, _BadLLM(), [], max_calls=4)
    assert out.state == CaseState.AWAITING_HUMAN
    assert out.draft is not None
    assert out.draft.fields["trade_id"] == "T-REAL-999"
    assert out.draft.fields["currency"] == "EUR"
    assert out.draft.fields["amount"] == "5000.00"
    assert out.draft.fields["original_msg_id"] == "PACS008-PAY-REJ-001"


def test_extract_canonical_draft_fields_reads_currency_from_inst_amount():
    pack = _pack_with_items(
        "pay-amt-001",
        (
            EvidenceRefItem(ref="inst:PI-001", field="amount", raw_value="EUR 5000.00"),
            EvidenceRefItem(ref="msg:PACS008-PAY-AMT-001", field="msg_type", raw_value="pacs.008"),
        ),
    )
    assert extract_canonical_draft_fields(pack) == {
        "currency": "EUR",
        "amount": "5000.00",
        "original_msg_id": "PACS008-PAY-AMT-001",
    }


def test_hybrid_runbook_retriever_falls_back_to_bm25_offline():
    sections = [
        RunbookSection(
            section_id="RB-AC04",
            title="Closed Beneficiary Account",
            category=Category.PAYMENT,
            applicable_codes=("PAY_REJECTED",),
            text="When reject reason AC04 occurs amend beneficiary instruction.",
        ),
        RunbookSection(
            section_id="RB-DUP",
            title="Duplicate Submission",
            category=Category.PAYMENT,
            applicable_codes=("PAY_DUPLICATE",),
            text="Close duplicate payment submissions after checking UETR.",
        ),
    ]
    retriever = HybridRunbookRetriever(sections, embed_model="", api_base="")
    assert not retriever.hybrid_enabled
    results = retriever.retrieve("AC04 beneficiary closed", top_k=1)
    assert results[0].section_id == "RB-AC04"
