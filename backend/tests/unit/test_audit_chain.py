"""Hash-chained tamper-evident audit verification (unit + API) and findings round-trip.

Covers verify_event_chain: valid chains, multi-event continuity, tamper detection
against a copied SQLite DB file with triggers dropped, plus the GET
/v1/cases/{case_id}/audit-verify endpoint and the structured findings summary
recorded in the investigation audit trail.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from exc_assistant.api.app import create_app
from exc_assistant.db.sqlite_repo import SQLiteRepository
from exc_assistant.fixtures.generator import generate_dataset
from fastapi.testclient import TestClient

MAKER = {"Authorization": "Bearer dev-maker-token"}


def _client(tmp_path: Path) -> tuple[TestClient, Path]:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    db_path = tmp_path / "test.db"
    app = create_app(db_path=db_path, data_dir=data_dir, xsd_dir=Path("data/xsd"))
    return TestClient(app), db_path


def test_append_event_forms_valid_hash_chain(tmp_path: Path) -> None:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    repo = SQLiteRepository(tmp_path / "chain.db")
    repo.append_event("c-1", "event_a", "actor-1", {"k": "v"}, model_version="m-1", prompt_version="p-1")
    repo.append_event("c-1", "event_b", "actor-2", {"k": "v2"})
    repo.append_event("c-2", "other_case_event", "actor-1", {})

    report = repo.verify_event_chain("c-1")
    assert report["valid"] is True
    assert report["checked"] == 2
    assert report["first_broken_seq"] is None
    assert report["reason"] is None

    report_all = repo.verify_event_chain()
    assert report_all["valid"] is True
    assert report_all["checked"] == 3

    events = repo.list_events("c-1")
    assert events[0].prev_hash is None
    assert events[1].prev_hash == events[0].event_hash
    assert len(events[0].event_hash) == 64


def test_verify_event_chain_detects_tampered_payload(tmp_path: Path) -> None:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    repo = SQLiteRepository(tmp_path / "chain.db")
    repo.append_event("c-1", "event_a", "actor-1", {"k": "v"})
    repo.append_event("c-1", "event_b", "actor-2", {"k": "v2"})
    repo.append_event("c-1", "event_c", "actor-3", {"k": "v3"})

    assert repo.verify_event_chain("c-1")["valid"] is True

    # Checkpoint WAL, then copy the DB file and tamper a copied table without triggers.
    conn = sqlite3.connect(str(tmp_path / "chain.db"))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    tampered = tmp_path / "tampered.db"
    shutil.copy2(tmp_path / "chain.db", tampered)

    tconn = sqlite3.connect(str(tampered))
    tconn.execute("DROP TRIGGER IF EXISTS trg_case_events_no_update")
    tconn.execute("DROP TRIGGER IF EXISTS trg_case_events_no_delete")
    tconn.execute("UPDATE case_events SET payload_json = ? WHERE seq = 2", ('{"k": "tampered"}',))
    tconn.commit()
    tconn.close()

    trepo = SQLiteRepository(tampered)
    report = trepo.verify_event_chain("c-1")
    assert report["valid"] is False
    assert report["checked"] == 3
    assert report["first_broken_seq"] == 2
    assert "event_hash mismatch" in report["reason"]


def test_verify_event_chain_detects_broken_prev_hash(tmp_path: Path) -> None:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    repo = SQLiteRepository(tmp_path / "chain.db")
    repo.append_event("c-1", "event_a", "actor-1", {"k": "v"})
    repo.append_event("c-1", "event_b", "actor-2", {"k": "v2"})

    conn = sqlite3.connect(str(tmp_path / "chain.db"))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    tampered = tmp_path / "tampered.db"
    shutil.copy2(tmp_path / "chain.db", tampered)

    tconn = sqlite3.connect(str(tampered))
    tconn.execute("DROP TRIGGER IF EXISTS trg_case_events_no_update")
    tconn.execute("UPDATE case_events SET prev_hash = '0' * 64 WHERE seq = 2")
    tconn.commit()
    tconn.close()

    trepo = SQLiteRepository(tampered)
    report = trepo.verify_event_chain("c-1")
    assert report["valid"] is False
    assert report["first_broken_seq"] == 2
    assert "prev_hash chain break" in report["reason"]


def test_verify_event_chain_empty_case(tmp_path: Path) -> None:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    repo = SQLiteRepository(tmp_path / "chain.db")
    assert repo.verify_event_chain("no-such-case") == {
        "valid": True,
        "checked": 0,
        "first_broken_seq": None,
        "reason": None,
    }


def test_audit_verify_endpoint(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    assert client.get("/v1/cases/pay-rej-002/audit-verify").status_code == 401
    res = client.get("/v1/cases/does-not-exist/audit-verify", headers=MAKER)
    assert res.status_code == 404, res.text

    client.post("/v1/cases/pay-rej-002/investigate", headers=MAKER)
    res = client.get("/v1/cases/pay-rej-002/audit-verify", headers=MAKER)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["case_id"] == "pay-rej-002"
    assert set(body) == {"case_id", "valid", "checked", "first_broken_seq", "reason"}
    assert body["valid"] is True
    assert isinstance(body["checked"], int) and body["checked"] >= 1


def test_findings_summary_recorded_in_investigation_audit_trail(tmp_path: Path) -> None:
    client, _ = _client(tmp_path)
    client.post("/v1/cases/pay-rej-002/investigate", headers=MAKER)
    events = client.get("/v1/cases/pay-rej-002/events", headers=MAKER).json()
    completed = [e for e in events if e["event_type"] == "workflow_completed"]
    assert completed, events
    payload = completed[-1]["payload"]
    assert "findings_summary" in payload
    summary = payload["findings_summary"]
    assert isinstance(summary, list) and len(summary) >= 1
    entry = summary[0]
    assert set(entry) == {
        "rule_id",
        "category",
        "status",
        "reason_code",
        "summary",
        "confidence",
        "evidence_refs",
    }
    assert entry["rule_id"] and entry["summary"] and isinstance(entry["evidence_refs"], list)
