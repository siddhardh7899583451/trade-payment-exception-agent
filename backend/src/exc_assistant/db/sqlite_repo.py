"""Zero-Docker SQLite repository with optimistic concurrency and append-only audit log."""

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

from exc_assistant.db.schema import SQLITE_SCHEMA_SQL
from exc_assistant.models.audit import CaseEvent
from exc_assistant.models.exception import ExceptionRecord
from exc_assistant.models.workflow import ExecutionRecord, WorkflowState


class VersionConflictError(RuntimeError):
    """Raised when If-Match case version does not match persisted version."""


class AppendOnlyViolation(RuntimeError):
    """Raised when code attempts to mutate or delete an audit event."""


def compute_proposal_hash(state: WorkflowState) -> str:
    """Bind human approval strictly to the exact repair proposal + draft content."""
    payload = {
        "case_id": state.case_id,
        "repair": state.repair.model_dump(mode="json") if state.repair else None,
        "draft": state.draft.model_dump(mode="json") if state.draft else None,
        "artifact_xml": state.validation.artifact_xml if state.validation else None,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class SQLiteRepository:
    def __init__(self, db_path: Path | str = Path("data/exc_assistant.db")) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        with closing(self._connect()) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=10000;")
            conn.executescript(SQLITE_SCHEMA_SQL)
            self._ensure_hash_chain_columns(conn)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10)
        conn.execute("PRAGMA busy_timeout=10000;")
        return conn

    @staticmethod
    def _ensure_hash_chain_columns(conn: sqlite3.Connection) -> None:
        """Additive migration: existing SQLite files upgrade seamlessly (nullable columns)."""
        existing = {row[1] for row in conn.execute("PRAGMA table_info(case_events)").fetchall()}
        if "event_hash" not in existing:
            conn.execute("ALTER TABLE case_events ADD COLUMN event_hash TEXT")
        if "prev_hash" not in existing:
            conn.execute("ALTER TABLE case_events ADD COLUMN prev_hash TEXT")

    @staticmethod
    def _event_canonical_bytes(
        case_id: str,
        event_type: str,
        actor: str,
        payload: dict[str, Any] | None,
        model_version: str | None,
        prompt_version: str | None,
        created_at: str,
    ) -> bytes:
        obj = {
            "actor": actor,
            "case_id": case_id,
            "created_at": created_at,
            "event_type": event_type,
            "model_version": model_version,
            "payload": payload or {},
            "prompt_version": prompt_version,
        }
        return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @classmethod
    def compute_event_hash(
        cls,
        case_id: str,
        event_type: str,
        actor: str,
        payload: dict[str, Any] | None,
        model_version: str | None,
        prompt_version: str | None,
        created_at: str,
    ) -> str:
        """Deterministic SHA-256 event hash over canonical event fields."""
        return hashlib.sha256(cls._event_canonical_bytes(case_id, event_type, actor, payload, model_version, prompt_version, created_at)).hexdigest()

    def upsert_exceptions(self, records: list[ExceptionRecord]) -> None:
        with closing(self._connect()) as conn, conn:
            for r in records:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO exceptions
                    (exception_id, case_id, category, code, severity, priority_score, status, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r.exception_id, r.case_id, r.category.value, r.code.value,
                        r.severity.value, r.priority_score, "OPEN", r.model_dump_json(),
                    ),
                )

    def list_exceptions(
        self, *, severity: str | None = None, category: str | None = None
    ) -> list[ExceptionRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if severity:
            clauses.append("severity = ?")
            params.append(severity.upper())
        if category:
            clauses.append("category = ?")
            params.append(category.lower())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT payload_json FROM exceptions {where} ORDER BY priority_score DESC, exception_id ASC"
        with closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [ExceptionRecord.model_validate_json(r[0]) for r in rows]

    def save_case(self, state: WorkflowState, *, expected_version: int | None = None) -> None:
        prop_hash = compute_proposal_hash(state)
        now = datetime.now(UTC).isoformat()
        with self._lock, closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT version FROM cases WHERE case_id = ?", (state.case_id,)
            ).fetchone()
            if expected_version is not None:
                if existing is None or int(existing[0]) != expected_version:
                    conn.rollback()
                    actual = None if existing is None else int(existing[0])
                    raise VersionConflictError(
                        f"Version mismatch for {state.case_id}: expected {expected_version}, actual {actual}"
                    )
                cursor = conn.execute(
                    """
                    UPDATE cases
                    SET state = ?, version = ?, proposal_hash = ?, state_json = ?, updated_at = ?
                    WHERE case_id = ? AND version = ?
                    """,
                    (
                        state.state.value, state.version, prop_hash, state.model_dump_json(),
                        now, state.case_id, expected_version,
                    ),
                )
                if cursor.rowcount != 1:
                    conn.rollback()
                    raise VersionConflictError(
                        f"Version mismatch for {state.case_id}: expected {expected_version}"
                    )
            else:
                conn.execute(
                    """
                    INSERT INTO cases (case_id, state, version, proposal_hash, state_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(case_id) DO UPDATE SET
                        state = excluded.state,
                        version = excluded.version,
                        proposal_hash = excluded.proposal_hash,
                        state_json = excluded.state_json,
                        updated_at = excluded.updated_at
                    """,
                    (state.case_id, state.state.value, state.version, prop_hash, state.model_dump_json(), now),
                )
            conn.commit()

    def get_case(self, case_id: str) -> WorkflowState | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT state_json FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        return None if row is None else WorkflowState.model_validate_json(row[0])

    def append_event(
        self,
        case_id: str,
        event_type: str,
        actor: str,
        payload: dict[str, Any] | None = None,
        *,
        model_version: str | None = None,
        prompt_version: str | None = None,
    ) -> CaseEvent:
        payload = payload or {}
        now = datetime.now(UTC)
        with closing(self._connect()) as conn, conn:
            prev_row = conn.execute(
                "SELECT event_hash FROM case_events WHERE case_id = ? ORDER BY seq DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            prev_hash = prev_row[0] if prev_row else None
            event_hash = self.compute_event_hash(
                case_id, event_type, actor, payload, model_version, prompt_version, now.isoformat()
            )
            ev = CaseEvent(
                event_id=f"ev-{uuid.uuid4().hex[:12]}",
                case_id=case_id,
                event_type=event_type,
                actor=actor,
                payload=payload,
                model_version=model_version,
                prompt_version=prompt_version,
                created_at=now,
                event_hash=event_hash,
                prev_hash=prev_hash,
            )
            conn.execute(
                """
                INSERT INTO case_events
                (event_id, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at, event_hash, prev_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev.event_id, ev.case_id, ev.event_type, ev.actor,
                    json.dumps(ev.payload, sort_keys=True, default=str),
                    ev.model_version, ev.prompt_version, ev.created_at.isoformat(),
                    ev.event_hash, ev.prev_hash,
                ),
            )
        return ev

    def list_events(self, case_id: str) -> list[CaseEvent]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT event_id, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at, event_hash, prev_hash
                FROM case_events WHERE case_id = ? ORDER BY seq ASC
                """,
                (case_id,),
            ).fetchall()
        return [
            CaseEvent(
                event_id=r[0],
                case_id=r[1],
                event_type=r[2],
                actor=r[3],
                payload=json.loads(r[4]),
                model_version=r[5],
                prompt_version=r[6],
                created_at=datetime.fromisoformat(r[7]),
                event_hash=r[8],
                prev_hash=r[9],
            )
            for r in rows
        ]

    def verify_event_chain(self, case_id: str | None = None) -> dict[str, Any]:
        """Verify the SHA-256 hash chain over case_events.

        Returns {valid, checked, first_broken_seq, reason}. A broken link means
        either the stored event_hash was recomputed differently (tampered payload)
        or prev_hash does not link to the previous event's event_hash.
        """
        with closing(self._connect()) as conn:
            if case_id is not None:
                rows = conn.execute(
                    """
                    SELECT seq, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at, prev_hash, event_hash
                    FROM case_events WHERE case_id = ? ORDER BY seq ASC
                    """,
                    (case_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT seq, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at, prev_hash, event_hash
                    FROM case_events ORDER BY case_id, seq ASC
                    """,
                ).fetchall()
        checked = len(rows)
        prev_by_case: dict[str, str | None] = {}
        for row in rows:
            seq = row[0]
            cid = row[1]
            if cid not in prev_by_case:
                prev_by_case[cid] = None
            prev = prev_by_case[cid]
            stored_prev = row[8]
            stored_hash = row[9]
            try:
                payload = json.loads(row[4])
            except (TypeError, ValueError):
                payload = None
            expected_hash = self.compute_event_hash(
                cid, row[2], row[3], payload, row[5], row[6], row[7]
            )
            if stored_hash != expected_hash:
                return {
                    "valid": False,
                    "checked": checked,
                    "first_broken_seq": seq,
                    "reason": f"event_hash mismatch at seq {seq}: stored content does not match canonical hash",
                }
            if stored_prev != prev:
                return {
                    "valid": False,
                    "checked": checked,
                    "first_broken_seq": seq,
                    "reason": f"prev_hash chain break at seq {seq}",
                }
            prev_by_case[cid] = stored_hash
        return {"valid": True, "checked": checked, "first_broken_seq": None, "reason": None}

    def get_execution_by_key(self, idempotency_key: str) -> ExecutionRecord | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT record_json FROM executions WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        return None if row is None else ExecutionRecord.model_validate_json(row[0])

    def save_execution(self, rec: ExecutionRecord) -> ExecutionRecord:
        existing = self.get_execution_by_key(rec.idempotency_key)
        if existing is not None:
            return existing
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO executions
                (execution_id, idempotency_key, case_id, case_version, proposal_hash, template_id, status, record_json, executed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.execution_id, rec.idempotency_key, rec.case_id, rec.case_version,
                    rec.proposal_hash, rec.template_id.value, rec.status,
                    rec.model_dump_json(), rec.executed_at.isoformat(),
                ),
            )
        return rec

    def get_analytics(self) -> dict[str, Any]:
        """Compute deterministic SLA, aging, exposure, and workflow metrics from SQLite."""
        from decimal import Decimal

        with closing(self._connect()) as conn:
            exc_rows = conn.execute("SELECT severity, category, payload_json FROM exceptions").fetchall()
            case_rows = conn.execute("SELECT state FROM cases").fetchall()
            event_count = int(conn.execute("SELECT COUNT(*) FROM case_events").fetchone()[0])

        by_severity: dict[str, int] = {}
        by_category: dict[str, int] = {}
        sla_buckets = {
            "critical_lte_2h": 0,
            "urgent_2h_to_8h": 0,
            "standard_8h_to_24h": 0,
            "extended_gt_24h": 0,
        }
        total_eur = Decimal("0")
        for severity, category, payload_json in exc_rows:
            sev_key = str(severity).upper()
            cat_key = str(category).lower()
            by_severity[sev_key] = by_severity.get(sev_key, 0) + 1
            by_category[cat_key] = by_category.get(cat_key, 0) + 1
            try:
                rec = ExceptionRecord.model_validate_json(payload_json)
                total_eur += rec.eur_equivalent
                hrs = rec.hours_to_cutoff
                if hrs <= Decimal("2"):
                    sla_buckets["critical_lte_2h"] += 1
                elif hrs <= Decimal("8"):
                    sla_buckets["urgent_2h_to_8h"] += 1
                elif hrs <= Decimal("24"):
                    sla_buckets["standard_8h_to_24h"] += 1
                else:
                    sla_buckets["extended_gt_24h"] += 1
            except (TypeError, ValueError):
                continue

        by_case_state: dict[str, int] = {}
        for (state_val,) in case_rows:
            key = str(state_val)
            by_case_state[key] = by_case_state.get(key, 0) + 1

        chain = self.verify_event_chain()
        return {
            "open_exceptions": len(exc_rows),
            "investigated_cases": len(case_rows),
            "total_eur_equivalent": str(total_eur.quantize(Decimal("0.01"))),
            "by_severity": dict(sorted(by_severity.items())),
            "by_category": dict(sorted(by_category.items())),
            "sla_buckets": sla_buckets,
            "by_case_state": dict(sorted(by_case_state.items())),
            "audit_events": event_count,
            "audit_chain_valid": bool(chain["valid"]),
        }

    def list_findings(
        self,
        *,
        status: str | None = None,
        rule_id: str | None = None,
        category: str | None = None,
        case_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Query structured findings recorded in workflow_completed audit events."""
        bounded_limit = max(1, min(int(limit), 500))
        clauses = ["event_type = 'workflow_completed'"]
        params: list[Any] = []
        if case_id:
            clauses.append("case_id = ?")
            params.append(case_id)
        sql = f"""
            SELECT case_id, payload_json, created_at
            FROM case_events
            WHERE {' AND '.join(clauses)}
            ORDER BY seq DESC
        """
        with closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()

        want_status = status.strip().lower() if status else None
        want_rule = rule_id.strip().lower() if rule_id else None
        want_cat = category.strip().lower() if category else None
        results: list[dict[str, Any]] = []
        for cid, payload_json, created_at in rows:
            try:
                payload = json.loads(payload_json)
            except (TypeError, ValueError):
                continue
            state_val = payload.get("state")
            items = payload.get("findings_summary")
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                if want_status and str(item.get("status", "")).lower() != want_status:
                    continue
                if want_rule and str(item.get("rule_id", "")).lower() != want_rule:
                    continue
                if want_cat and str(item.get("category", "")).lower() != want_cat:
                    continue
                results.append(
                    {
                        "case_id": cid,
                        "state": state_val,
                        "recorded_at": created_at,
                        "rule_id": item.get("rule_id"),
                        "category": item.get("category"),
                        "status": item.get("status"),
                        "reason_code": item.get("reason_code"),
                        "summary": item.get("summary"),
                        "confidence": item.get("confidence"),
                        "evidence_refs": item.get("evidence_refs", []),
                    }
                )
                if len(results) >= bounded_limit:
                    return results
        return results
