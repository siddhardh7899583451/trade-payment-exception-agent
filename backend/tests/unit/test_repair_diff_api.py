"""End-to-end API regression tests for repair-diff, proposal hash binding, and execution modes."""

from __future__ import annotations

from pathlib import Path

import pytest
from exc_assistant.api.app import create_app
from exc_assistant.fixtures.generator import generate_dataset
from fastapi.testclient import TestClient

MAKER = {"Authorization": "Bearer dev-maker-token"}
CHECKER = {"Authorization": "Bearer dev-checker-token"}


def _client(tmp_path: Path) -> TestClient:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    app = create_app(db_path=tmp_path / "test.db", data_dir=data_dir, xsd_dir=Path("data/xsd"))
    return TestClient(app)


def _investigate(client: TestClient, case_id: str) -> tuple[str, dict]:
    res = client.post(f"/v1/cases/{case_id}/investigate", headers=MAKER)
    assert res.status_code == 200, res.text
    return res.headers["ETag"], res.json()


def test_repair_diff_contract_and_proposal_hash_binding(tmp_path: Path) -> None:
    client = _client(tmp_path)
    etag, _ = _investigate(client, "pay-rej-002")

    assert client.get("/v1/cases/pay-rej-002/repair-diff").status_code == 401

    diff = client.get("/v1/cases/pay-rej-002/repair-diff", headers=MAKER)
    assert diff.status_code == 200, diff.text
    body = diff.json()
    assert body["case_id"] == "pay-rej-002"
    assert isinstance(body["version"], int)
    assert body["template_id"] == "AMEND_BENEFICIARY_INSTRUCTION"
    assert isinstance(body["proposal_hash"], str) and len(body["proposal_hash"]) == 64
    assert isinstance(body["changes"], list) and len(body["changes"]) >= 1
    for row in body["changes"]:
        assert set(row) == {"field", "original", "proposed", "source_ref", "reason"}

    decision = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER, "If-Match": etag},
        json={"outcome": "approve", "note": "approve after diff review"},
    )
    assert decision.status_code == 200, decision.text
    decided = decision.json()
    assert decided["decision"]["proposal_hash"] == body["proposal_hash"]

    events = client.get("/v1/cases/pay-rej-002/events", headers=MAKER).json()
    decision_events = [e for e in events if e["event_type"] == "decision_recorded"]
    assert decision_events
    assert decision_events[-1]["payload"]["proposal_hash"] == body["proposal_hash"]

    # Proposal hash stays stable after the decision because it binds repair/draft/artifact only.
    after = client.get("/v1/cases/pay-rej-002/repair-diff", headers=MAKER)
    assert after.status_code == 200
    assert after.json()["proposal_hash"] == body["proposal_hash"]
    assert after.json()["version"] == body["version"] + 1


def test_repair_diff_404_for_unknown_uninvestigated_and_no_proposal(tmp_path: Path) -> None:
    client = _client(tmp_path)

    assert client.get("/v1/cases/does-not-exist/repair-diff", headers=MAKER).status_code == 404
    # Seeded but not yet investigated.
    assert client.get("/v1/cases/pay-rej-001/repair-diff", headers=MAKER).status_code == 404

    # Investigated case that escalates with no repair proposal.
    _investigate(client, "pay-san-001")
    no_prop = client.get("/v1/cases/pay-san-001/repair-diff", headers=MAKER)
    assert no_prop.status_code == 404
    assert no_prop.json()["code"] == "no_repair_proposal"


def test_sandbox_execution_mode_records_sandbox_simulated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EXC_EXECUTION_MODE", "sandbox")
    client = _client(tmp_path)
    etag, _ = _investigate(client, "pay-rej-002")

    res = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER, "If-Match": etag},
        json={"outcome": "approve", "note": "sandbox simulation"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["state"] == "EXECUTED"
    assert body["execution"]["status"] == "SANDBOX_SIMULATED"

    events = client.get("/v1/cases/pay-rej-002/events", headers=MAKER).json()
    exec_event = next(e for e in events if e["event_type"] == "execution_recorded")
    assert exec_event["payload"]["adapter_mode"] == "sandbox"
    assert exec_event["payload"]["status"] == "SANDBOX_SIMULATED"


def test_production_execution_blocked_when_enable_flag_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("EXC_ENABLE_PROD_EXECUTION", raising=False)
    monkeypatch.setenv("EXC_EXECUTION_MODE", "production")
    client = _client(tmp_path)
    etag, _ = _investigate(client, "pay-rej-002")

    res = client.post(
        "/v1/cases/pay-rej-002/decision",
        headers={**CHECKER, "If-Match": etag},
        json={"outcome": "approve", "note": "should be blocked"},
    )
    assert res.status_code == 403
    body = res.json()
    assert body["code"] == "unauthorized_execution"
    assert "disabled by default" in body["detail"]

    # Decision did not mutate the case: it is still awaiting human approval.
    state = client.get("/v1/cases/pay-rej-002", headers=MAKER)
    assert state.status_code == 200
    assert state.json()["state"] == "AWAITING_HUMAN"
