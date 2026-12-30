"""Phase 5 tests: CSV formula-safe findings export and tamper-evident case audit bundle export."""

from __future__ import annotations

from pathlib import Path

from exc_assistant.api.app import create_app
from exc_assistant.fixtures.generator import generate_dataset
from fastapi.testclient import TestClient

MAKER = {"Authorization": "Bearer dev-maker-token"}


def _client(tmp_path: Path) -> TestClient:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    app = create_app(db_path=tmp_path / "phase5.db", data_dir=data_dir, xsd_dir=Path("data/xsd"))
    return TestClient(app)


def test_phase5_export_endpoints(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/v1/export/findings.csv").status_code == 401
    assert client.get("/v1/cases/missing/export", headers=MAKER).status_code == 404

    assert client.post("/v1/ingest/batch", headers=MAKER).status_code == 200
    excs = client.get("/v1/exceptions", headers=MAKER).json()
    assert excs
    cid = excs[0]["case_id"]
    assert client.post(f"/v1/cases/{cid}/investigate", headers=MAKER).status_code == 200

    csv_res = client.get(f"/v1/export/findings.csv?case_id={cid}", headers=MAKER)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    lines = csv_res.text.strip().splitlines()
    assert lines[0].startswith("case_id,state,recorded_at,rule_id,category,status")
    assert len(lines) >= 2

    bundle_res = client.get(f"/v1/cases/{cid}/export", headers=MAKER)
    assert bundle_res.status_code == 200
    bundle = bundle_res.json()
    assert bundle["case_id"] == cid
    assert bundle["proposal_hash"]
    assert bundle["audit_verify"]["valid"] is True
    assert isinstance(bundle["findings"], list)
    assert isinstance(bundle["events"], list) and len(bundle["events"]) >= 1
