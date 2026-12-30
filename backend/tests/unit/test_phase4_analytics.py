"""Phase 4 tests: SLA/aging analytics and queryable findings history (unit + API)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from exc_assistant.api.app import create_app
from exc_assistant.db.sqlite_repo import SQLiteRepository
from exc_assistant.fixtures.generator import generate_dataset
from exc_assistant.models.enums import Category, ExceptionCode, Severity
from exc_assistant.models.exception import ExceptionRecord
from fastapi.testclient import TestClient

MAKER = {"Authorization": "Bearer dev-maker-token"}


def _client(tmp_path: Path) -> TestClient:
    data_dir = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=data_dir)
    app = create_app(db_path=tmp_path / "phase4.db", data_dir=data_dir, xsd_dir=Path("data/xsd"))
    return TestClient(app)


def _sample_exception(
    exc_id: str,
    case_id: str,
    *,
    category: Category,
    severity: Severity,
    hours_to_cutoff: str,
    eur_equivalent: str,
) -> ExceptionRecord:
    return ExceptionRecord(
        exception_id=exc_id,
        case_id=case_id,
        category=category,
        code=ExceptionCode.PAY_AMOUNT_MISMATCH,
        severity=severity,
        priority_score=80,
        eur_equivalent=Decimal(eur_equivalent),
        hours_to_cutoff=Decimal(hours_to_cutoff),
        summary=f"Test exception {exc_id}",
        detected_at=datetime.now(UTC),
    )


def test_analytics_empty_db(tmp_path: Path) -> None:
    repo = SQLiteRepository(tmp_path / "empty.db")
    snap = repo.get_analytics()
    assert snap["open_exceptions"] == 0
    assert snap["investigated_cases"] == 0
    assert snap["total_eur_equivalent"] == "0.00"
    assert snap["audit_chain_valid"] is True
    assert all(v == 0 for v in snap["sla_buckets"].values())


def test_analytics_sla_buckets_and_exposure(tmp_path: Path) -> None:
    repo = SQLiteRepository(tmp_path / "sla.db")
    repo.upsert_exceptions([
        _sample_exception("e-1", "c-1", category=Category.PAYMENT, severity=Severity.HIGH, hours_to_cutoff="1.5", eur_equivalent="100.25"),
        _sample_exception("e-2", "c-2", category=Category.PAYMENT, severity=Severity.MEDIUM, hours_to_cutoff="6.0", eur_equivalent="250.50"),
        _sample_exception("e-3", "c-3", category=Category.TRADE, severity=Severity.LOW, hours_to_cutoff="18.0", eur_equivalent="49.25"),
        _sample_exception("e-4", "c-4", category=Category.TRADE, severity=Severity.LOW, hours_to_cutoff="36.0", eur_equivalent="10.00"),
    ])
    snap = repo.get_analytics()
    assert snap["open_exceptions"] == 4
    assert snap["total_eur_equivalent"] == "410.00"
    assert snap["by_category"] == {"payment": 2, "trade": 2}
    assert snap["by_severity"]["HIGH"] == 1
    assert snap["by_severity"]["LOW"] == 2
    assert snap["sla_buckets"] == {
        "critical_lte_2h": 1,
        "urgent_2h_to_8h": 1,
        "standard_8h_to_24h": 1,
        "extended_gt_24h": 1,
    }


def test_list_findings_filters(tmp_path: Path) -> None:
    repo = SQLiteRepository(tmp_path / "findings.db")
    repo.append_event(
        "c-1",
        "workflow_completed",
        "maker",
        {
            "state": "AWAITING_HUMAN",
            "findings_summary": [
                {
                    "rule_id": "PAY-AMT-01",
                    "category": "payment",
                    "status": "FAIL",
                    "reason_code": "AMOUNT_MISMATCH",
                    "summary": "Amount mismatch",
                    "confidence": "1.00",
                    "evidence_refs": ["msg:1"],
                },
                {
                    "rule_id": "PAY-CCY-01",
                    "category": "payment",
                    "status": "PASS",
                    "reason_code": "MATCH",
                    "summary": "Currency matched",
                    "confidence": "1.00",
                    "evidence_refs": [],
                },
            ],
        },
    )
    repo.append_event(
        "c-2",
        "workflow_completed",
        "maker",
        {
            "state": "AWAITING_HUMAN",
            "findings_summary": [
                {
                    "rule_id": "TRD-DOC-01",
                    "category": "trade",
                    "status": "FAIL",
                    "reason_code": "MISSING_DOC",
                    "summary": "Missing invoice",
                    "confidence": "0.95",
                    "evidence_refs": [],
                },
            ],
        },
    )
    assert len(repo.list_findings()) == 3
    assert len(repo.list_findings(status="fail")) == 2
    assert len(repo.list_findings(rule_id="PAY-AMT-01")) == 1
    assert len(repo.list_findings(category="trade")) == 1
    assert len(repo.list_findings(case_id="c-1")) == 2
    assert len(repo.list_findings(limit=1)) == 1


def test_phase4_api_endpoints(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert client.get("/v1/analytics").status_code == 401
    assert client.get("/v1/findings").status_code == 401

    ingest = client.post("/v1/ingest/batch", headers=MAKER)
    assert ingest.status_code == 200

    analytics = client.get("/v1/analytics", headers=MAKER)
    assert analytics.status_code == 200
    body = analytics.json()
    assert body["open_exceptions"] > 0
    assert body["audit_chain_valid"] is True
    assert "sla_buckets" in body

    excs = client.get("/v1/exceptions", headers=MAKER).json()
    assert excs
    target_case = excs[0]["case_id"]
    inv = client.post(f"/v1/cases/{target_case}/investigate", headers=MAKER)
    assert inv.status_code == 200

    findings = client.get(f"/v1/findings?case_id={target_case}", headers=MAKER)
    assert findings.status_code == 200
    payload = findings.json()
    assert payload["count"] == len(payload["findings"])
    assert all(f["case_id"] == target_case for f in payload["findings"])
