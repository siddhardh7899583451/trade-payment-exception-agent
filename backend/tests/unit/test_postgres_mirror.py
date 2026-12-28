"""PostgreSQL mirror tests (opt-in: set EXC_TEST_PG_URL=postgresql://... to run).

Covers repository parity with SQLite, append-only audit triggers, optimistic
concurrency, idempotent executions, checkpointer/custom-case persistence, and
the FastAPI maker/checker flow surviving an app restart against PostgreSQL.
"""

import os
from datetime import UTC, datetime

import pytest
from exc_assistant.api.app import create_app
from exc_assistant.db.postgres_repo import (
    PostgresCheckpointer,
    PostgresCustomCaseRepository,
    PostgresRepository,
)
from exc_assistant.db.sqlite_repo import AppendOnlyViolation, VersionConflictError
from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.models.enums import CaseState, RepairTemplateId
from exc_assistant.models.workflow import ExecutionRecord, WorkflowState
from exc_assistant.paths import XSD_DIR
from fastapi.testclient import TestClient

PG_URL = os.getenv("EXC_TEST_PG_URL", "").strip()
pytestmark = pytest.mark.skipif(not PG_URL, reason="EXC_TEST_PG_URL not set (PostgreSQL mirror is opt-in)")

MAKER = {"Authorization": "Bearer dev-maker-token"}
CHECKER = {"Authorization": "Bearer dev-checker-token"}


@pytest.fixture()
def pg_url() -> str:
    repo = PostgresRepository(PG_URL)
    import psycopg

    with psycopg.connect(repo._url) as conn, conn.cursor() as cur:
        cur.execute(
            "TRUNCATE exceptions, cases, executions, case_events, workflow_checkpoints, custom_cases"
        )
        conn.commit()
    return PG_URL


def _state(case_id: str, version: int = 2) -> WorkflowState:
    return WorkflowState(case_id=case_id, state=CaseState.AWAITING_HUMAN, version=version)


def test_repository_parity_and_append_only_audit(pg_url: str, tmp_path) -> None:
    repo = PostgresRepository(pg_url)

    # Exceptions upsert + filters
    gen_dir = tmp_path / "generated"
    generate_dataset(seed=42, out_dir=gen_dir)
    from exc_assistant.engine.reconciler import ReconciliationEngine

    bundles, _labels, ref_data, _runbooks = load_dataset(gen_dir)
    summary = ReconciliationEngine(xsd_dir=XSD_DIR).reconcile_batch(bundles, ref_data)
    all_excs = [e for r in summary.results for e in r.exceptions]
    assert len(all_excs) == 99 and len({e.case_id for e in all_excs}) == 96
    repo.upsert_exceptions(all_excs)
    repo.upsert_exceptions(all_excs)  # idempotent upsert
    listed = repo.list_exceptions()
    assert len(listed) == 99
    assert len(repo.list_exceptions(category="payment")) == 57
    assert len(repo.list_exceptions(category="trade")) == 42
    high = repo.list_exceptions(severity="HIGH")
    assert all(e.severity.value == "HIGH" for e in high)

    # Cases + optimistic concurrency
    repo.save_case(_state("pg-case-1", version=2))
    got = repo.get_case("pg-case-1")
    assert got is not None and got.version == 2 and got.state == CaseState.AWAITING_HUMAN
    repo.save_case(_state("pg-case-1", version=3), expected_version=2)
    with pytest.raises(VersionConflictError):
        repo.save_case(_state("pg-case-1", version=4), expected_version=2)
    assert repo.get_case("pg-case-1").version == 3
    assert repo.get_case("does-not-exist") is None

    # Append-only events (UPDATE/DELETE rejected by triggers)
    ev1 = repo.append_event("pg-case-1", "investigation_completed", "maker-1", {"n": 1}, model_version="m", prompt_version="p")
    ev2 = repo.append_event("pg-case-1", "decision_recorded", "checker-1", {"outcome": "approve"})
    events = repo.list_events("pg-case-1")
    assert [e.event_id for e in events] == [ev1.event_id, ev2.event_id]
    assert events[0].payload == {"n": 1} and events[0].model_version == "m"
    with pytest.raises(AppendOnlyViolation):
        repo.mutate_event_for_test(ev1.event_id, delete=False)
    with pytest.raises(AppendOnlyViolation):
        repo.mutate_event_for_test(ev1.event_id, delete=True)
    events_after = repo.list_events("pg-case-1")
    assert len(events_after) == 2 and events_after[0].actor == "maker-1"

    # Idempotent executions
    rec = ExecutionRecord(
        execution_id="exec-pg-1",
        case_id="pg-case-1",
        case_version=3,
        idempotency_key="idem-pg-1",
        proposal_hash="hash-1",
        template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION,
        status="APPLIED_MOCK",
        executed_at=datetime.now(UTC),
    )
    first = repo.save_execution(rec)
    second = repo.save_execution(
        rec.model_copy(update={"execution_id": "exec-pg-2", "proposal_hash": "hash-2"})
    )
    assert second.execution_id == first.execution_id == "exec-pg-1"
    assert repo.get_execution_by_key("idem-pg-1").proposal_hash == "hash-1"

    # Checkpointer
    cp = PostgresCheckpointer(pg_url)
    assert cp.load("pg-case-1") is None
    cp.save(_state("pg-case-1", version=5))
    loaded = cp.load("pg-case-1")
    assert loaded is not None and loaded.version == 5

    # Custom cases
    custom = PostgresCustomCaseRepository(pg_url)
    assert custom.list_cases() == []
    payload = {
        "case_id": "custom-exc-pg-1",
        "spec": {"scenario": "x"},
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "is_custom": True,
    }
    custom.save_case(payload)
    custom.save_case({**payload, "updated_at": "2026-01-02T00:00:00+00:00", "investigated": True})
    fetched = custom.get_case("custom-exc-pg-1")
    assert fetched["investigated"] is True and fetched["updated_at"].startswith("2026-01-02")
    assert len(custom.list_cases()) == 1
    assert custom.delete_case("custom-exc-pg-1") is True
    assert custom.delete_case("custom-exc-pg-1") is False
    assert custom.get_case("custom-exc-pg-1") is None


def test_pgvector_extension_available(pg_url: str) -> None:
    repo = PostgresRepository(pg_url)
    if not repo.vector_enabled:
        pytest.skip("pgvector extension is not installed in this PostgreSQL instance")
    import psycopg

    with psycopg.connect(repo._url) as conn, conn.cursor() as cur:
        cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        assert cur.fetchone() is not None
        cur.execute("SELECT '[1,2,3]'::vector(3)")
        assert cur.fetchone()[0] == "[1,2,3]"
        cur.execute("SELECT to_regclass('public.runbook_chunks')")
        assert cur.fetchone()[0] == "runbook_chunks"


def test_api_maker_checker_flow_on_postgres(pg_url: str, tmp_path) -> None:
    data_dir = tmp_path / "generated"
    generate_dataset(seed=42, out_dir=data_dir)

    client = TestClient(create_app(db_url=pg_url, data_dir=data_dir, xsd_dir=XSD_DIR))
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["storage"] == "postgres"

    # Auth + ingest
    assert client.post("/v1/ingest/batch").status_code == 401
    ing = client.post("/v1/ingest/batch", headers=MAKER)
    assert ing.status_code == 200, ing.text
    assert ing.json()["total_cases"] == 126
    assert ing.json()["clean_cases"] == 30
    assert ing.json()["exception_cases"] == 96
    assert len(client.get("/v1/exceptions", headers=MAKER).json()) == 99
    assert len(client.get("/v1/exceptions?category=payment", headers=MAKER).json()) == 57

    # Investigate -> AWAITING_HUMAN -> checker approves with If-Match
    inv = client.post("/v1/cases/pay-rej-002/investigate", headers=MAKER)
    assert inv.status_code == 200, inv.text
    etag = inv.headers["ETag"]
    assert inv.json()["state"] == "AWAITING_HUMAN"

    # Maker cannot decide
    assert client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**MAKER, "If-Match": etag},
        json={"outcome": "approve"},
    ).status_code == 403

    dec = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER, "If-Match": etag},
        json={"outcome": "approve", "note": "pg mirror smoke"},
    )
    assert dec.status_code == 200, dec.text
    assert dec.json()["state"] == "EXECUTED"
    assert dec.json()["execution"]["status"] == "APPLIED_MOCK"
    events = client.get("/v1/cases/pay-rej-002/events", headers=CHECKER).json()
    assert [e["event_type"] for e in events] == [
        "workflow_completed", "execution_recorded", "decision_recorded",
    ]

    # Stale If-Match
    stale = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER, "If-Match": etag},
        json={"outcome": "approve"},
    )
    assert stale.status_code == 412

    # Custom case create/list/delete through the API on PostgreSQL
    created = client.post(
        "/v1/custom-cases",
        headers=MAKER,
        json={
            "case_id": "custom-exc-pg-mirror",
            "spec": {"scenario": "clean-trade", "case_type": "trade"},
        },
    )
    assert created.status_code == 200, created.text
    assert any(c["case_id"] == "custom-exc-pg-mirror" for c in client.get("/v1/custom-cases", headers=MAKER).json())
    assert client.delete("/v1/custom-cases/custom-exc-pg-mirror", headers=MAKER).status_code == 200

    # Restart app on the same PostgreSQL DB: case + events persist
    client2 = TestClient(create_app(db_url=pg_url, data_dir=data_dir, xsd_dir=XSD_DIR))
    persisted = client2.get("/v1/cases/pay-rej-002", headers=CHECKER)
    assert persisted.status_code == 200, persisted.text
    assert persisted.json()["state"] == "EXECUTED"
    events2 = client2.get("/v1/cases/pay-rej-002/events", headers=CHECKER).json()
    assert len(events2) == 3
