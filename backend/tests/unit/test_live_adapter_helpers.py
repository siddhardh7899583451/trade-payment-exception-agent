"""Unit tests for live-LLM adapter helpers and storage URL resolution (no network)."""

import pytest
from exc_assistant.db.postgres_repo import is_postgres_url, normalize_postgres_url
from exc_assistant.llm.client import LLMOutputError
from exc_assistant.llm.litellm_adapter import (
    _extract_json_object,
    _normalize_refs,
    _sanitize_repair_proposal,
    render_pack,
    repair_contract,
    root_cause_contract,
)
from exc_assistant.models.enums import RepairTemplateId, RootCauseCode
from exc_assistant.models.exception import EvidenceRefItem
from exc_assistant.models.workflow import (
    EvidenceBoundValue,
    EvidencePack,
    RepairProposal,
    RootCauseOutput,
)


def _pack() -> EvidencePack:
    return EvidencePack(
        case_id="pay-rej-001",
        exceptions=(),
        items=(
            EvidenceRefItem(ref="msg:PACS008-PAY-REJ-001", field="reject_reason", raw_value="AC04"),
            EvidenceRefItem(ref="trade:T-1", field="price", raw_value="43.35"),
        ),
        runbook_refs=("rb:payments-1",),
    )


def test_extract_json_object_tolerates_fences_and_prose() -> None:
    assert _extract_json_object('{"a": 1}') == {"a": 1}
    assert _extract_json_object('```json\n{"a": 2}\n```') == {"a": 2}
    assert _extract_json_object('Here is the answer: {"a": 3} thanks') == {"a": 3}
    with pytest.raises(LLMOutputError):
        _extract_json_object("not json at all")
    with pytest.raises(LLMOutputError):
        _extract_json_object("[1, 2]")


def test_normalize_refs_cleans_small_model_formatting_slips() -> None:
    refs = _normalize_refs([
        'ref="msg:PACS008-PAY-REJ-001"',
        "ref of trade:T-1",
        "trade:T-1 | price | 43.35",
        '"rb:payments-1"',
        "msg:PACS008-PAY-REJ-001",
    ], _pack())
    assert refs == ("msg:PACS008-PAY-REJ-001", "trade:T-1", "rb:payments-1")


def test_sanitize_repair_proposal_repairs_only_ref_formatting() -> None:
    pack = _pack()
    proposal = RepairProposal(
        template_id=RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT,
        inputs={
            "case_id": EvidenceBoundValue(value="pay-rej-001", source_ref='msg:PACS008-PAY-REJ-001 field="x"'),
            "root_cause": EvidenceBoundValue(value="UNKNOWN_NEEDS_REVIEW", source_ref="CONST:taxonomy"),
            "primary_evidence": EvidenceBoundValue(
                value="AC04", source_ref='ref="msg:PACS008-PAY-REJ-001" field="reject_reason"'
            ),
        },
    )
    fixed = _sanitize_repair_proposal(proposal, pack)
    assert fixed.inputs["case_id"].source_ref == "msg:PACS008-PAY-REJ-001"
    assert fixed.inputs["primary_evidence"].source_ref == "msg:PACS008-PAY-REJ-001"
    assert fixed.inputs["root_cause"].source_ref == "CONST:taxonomy"
    # values are never rewritten
    assert fixed.inputs["primary_evidence"].value == "AC04"

    # An unknown, unparseable ref is left untouched so deterministic validation rejects it.
    bad = proposal.model_copy(update={
        "inputs": {**proposal.inputs, "primary_evidence": EvidenceBoundValue(value="AC04", source_ref="made:up")}
    })
    assert _sanitize_repair_proposal(bad, pack).inputs["primary_evidence"].source_ref == "made:up"


def test_render_pack_and_contracts_expose_only_public_taxonomy() -> None:
    pack = _pack()
    rendered = render_pack(pack)
    assert "CASE_ID: pay-rej-001" in rendered
    assert 'ref="msg:PACS008-PAY-REJ-001"' in rendered
    assert "VALID REFS" in rendered and "rb:payments-1" in rendered

    root = root_cause_contract()
    for code in RootCauseCode:
        assert code.value in root
    allowed = repair_contract(
        RootCauseOutput(code=RootCauseCode.CONFIRMATION_KEYING_ERROR, explanation="x", evidence_refs=("trade:T-1",))
    )
    allowed_line = next(line for line in allowed.splitlines() if line.startswith("ALLOWED REPAIR TEMPLATES"))
    assert "REQUEST_CONFIRMATION_AMENDMENT" in allowed_line
    assert "CLOSE_DUPLICATE" not in allowed_line


def test_postgres_url_helpers() -> None:
    assert is_postgres_url("postgresql://u:p@localhost:5432/db")
    assert is_postgres_url("postgres://u:p@localhost:5432/db")
    assert is_postgres_url("postgresql+psycopg://u:p@localhost:5432/db")
    assert is_postgres_url("postgres+psycopg://u:p@localhost:5432/db")
    assert not is_postgres_url("sqlite:///tmp/x.db")
    assert not is_postgres_url(None)
    assert normalize_postgres_url("postgresql+psycopg://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalize_postgres_url("postgres://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalize_postgres_url("postgresql://u:p@h/db") == "postgresql://u:p@h/db"
