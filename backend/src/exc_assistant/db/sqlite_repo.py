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

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10)
        conn.execute("PRAGMA busy_timeout=10000;")
        return conn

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
        ev = CaseEvent(
            event_id=f"ev-{uuid.uuid4().hex[:12]}",
            case_id=case_id,
            event_type=event_type,
            actor=actor,
            payload=payload or {},
            model_version=model_version,
            prompt_version=prompt_version,
            created_at=datetime.now(UTC),
        )
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO case_events
                (event_id, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev.event_id, ev.case_id, ev.event_type, ev.actor,
                    json.dumps(ev.payload, sort_keys=True, default=str),
                    ev.model_version, ev.prompt_version, ev.created_at.isoformat(),
                ),
            )
        return ev

    def list_events(self, case_id: str) -> list[CaseEvent]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT event_id, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at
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
            )
            for r in rows
        ]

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
