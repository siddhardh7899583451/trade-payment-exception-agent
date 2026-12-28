"""Tests for M4 FastAPI, If-Match concurrency, idempotency, append-only audit, PII redaction."""

import sqlite3
from pathlib import Path

import pytest
from exc_assistant.api.app import create_app
from exc_assistant.db.sqlite_repo import SQLiteRepository
from exc_assistant.fixtures.generator import generate_dataset
from exc_assistant.llm.client import LLMCallRecord
from exc_assistant.models.workflow import WorkflowState
from exc_assistant.observability.cost_ledger import CostLedger
from exc_assistant.observability.logging import format_json_log, redact_pii
from exc_assistant.tools.executor import UnauthorizedExecutionError, apply_repair_mock
from fastapi.testclient import TestClient

HEADERS = {"Authorization": "Bearer dev-maker-token"}
CHECKER_HEADERS = {"Authorization": "Bearer dev-checker-token"}


def _make_client(tmp_path: Path) -> tuple[TestClient, Path]:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    db_path = tmp_path / "test.db"
    app = create_app(db_path=db_path, data_dir=data_dir, xsd_dir=Path("data/xsd"))
    return TestClient(app), db_path


def test_full_maker_checker_flow_and_stale_if_match(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    assert client.get("/health").status_code == 200

    # Auth required
    assert client.post("/v1/ingest/batch").status_code == 401

    ing = client.post("/v1/ingest/batch", headers=HEADERS)
    assert ing.status_code == 200
    assert ing.json()["clean_cases"] == 30
    assert ing.json()["exception_cases"] == 96

    # Clean case never enters workflow
    clean_res = client.post("/v1/cases/trd-clean-001/investigate", headers=HEADERS)
    assert clean_res.status_code == 409

    # Investigate AC04 rejected payment
    inv = client.post("/v1/cases/pay-rej-002/investigate", headers=HEADERS)
    assert inv.status_code == 200
    etag = inv.headers["ETag"]
    assert inv.json()["state"] == "AWAITING_HUMAN"

    # Artifact returns XSD-valid pacs.008 XML
    art = client.get("/v1/cases/pay-rej-002/artifact", headers=HEADERS)
    assert art.status_code == 200
    assert "FIToFICstmrCdtTrf" in art.text

    # Maker cannot decide (checker-only gate)
    maker_decision = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**HEADERS, "If-Match": etag},
        json={"outcome": "approve", "note": "maker should be blocked"},
    )
    assert maker_decision.status_code == 403

    # Stale If-Match rejected with 412
    stale = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER_HEADERS, "If-Match": '"999"'},
        json={"outcome": "approve", "note": "stale"},
    )
    assert stale.status_code == 412

    # Valid checker approval executes mock once
    ok = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER_HEADERS, "If-Match": etag},
        json={"outcome": "approve", "note": "looks good"},
    )
    assert ok.status_code == 200
    assert ok.json()["state"] == "EXECUTED"
    assert ok.json()["execution"]["status"] == "APPLIED_MOCK"

    # Audit events present
    evs = client.get("/v1/cases/pay-rej-002/events", headers=HEADERS)
    assert evs.status_code == 200
    types = [e["event_type"] for e in evs.json()]
    assert "workflow_completed" in types
    assert "execution_recorded" in types
    assert "decision_recorded" in types


def test_idempotent_replay_and_unapproved_block(tmp_path: Path) -> None:
    client, db_path = _make_client(tmp_path)
    repo = SQLiteRepository(db_path)

    # Unapproved state cannot execute
    with pytest.raises(UnauthorizedExecutionError):
        apply_repair_mock(WorkflowState(case_id="x"), repo)

    # Run full approval then replay executor directly -> same execution_id, no duplicate
    inv = client.post("/v1/cases/pay-rej-002/investigate", headers=HEADERS)
    etag = inv.headers["ETag"]
    client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER_HEADERS, "If-Match": etag},
        json={"outcome": "approve"},
    )
    executed_state = repo.get_case("pay-rej-002")
    assert executed_state is not None
    rec1, replayed1 = apply_repair_mock(executed_state, repo)
    assert replayed1 is True
    assert rec1.execution_id == executed_state.execution.execution_id  # type: ignore[union-attr]


def test_append_only_triggers_block_update_and_delete(tmp_path: Path) -> None:
    _, db_path = _make_client(tmp_path)
    repo = SQLiteRepository(db_path)
    repo.append_event("c-1", "test_event", "actor-1", {"k": "v"})

    conn = sqlite3.connect(str(db_path))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE case_events SET actor = 'tampered'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM case_events")
    conn.close()


def test_console_ui_served_and_live_eval_guard(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    ui = client.get("/")
    assert ui.status_code == 200
    assert "Trade &amp; Payment Exception Console" in ui.text

    from exc_assistant.eval.workflow_eval import evaluate_workflow_live
    with pytest.raises(ValueError, match="EXC_LLM_MODEL"):
        evaluate_workflow_live(model_id="")


def test_oversized_payload_and_pii_redaction(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    huge = "x" * 1_100_000
    resp = client.post("/v1/ingest/batch", headers={**HEADERS, "Content-Type": "application/json"}, content=huge)
    assert resp.status_code == 413

    raw = "Sending to DE89370400440532013000 with Bearer secret-token-123"
    masked = redact_pii(raw)
    assert "DE89370400440532013000" not in masked
    assert "3000" in masked
    assert "secret-token-123" not in masked
    assert "REDACTED_IBAN" in format_json_log("test", msg=raw)

    ledger = CostLedger()
    ledger.record(LLMCallRecord(case_id="c1", node="n", model_id="scripted-v1", prompt_version="h", attempt=1, tokens_in=500, tokens_out=100))
    assert ledger.summarize_case("c1").cost_usd == 0
