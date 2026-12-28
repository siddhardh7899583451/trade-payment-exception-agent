"""PostgreSQL mirror adapters (lazy psycopg import so zero-Docker SQLite stays the default)."""

import json
import uuid
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from exc_assistant.db.postgres_schema import (
    POSTGRES_SCHEMA_STATEMENTS,
    POSTGRES_VECTOR_STATEMENTS,
)
from exc_assistant.db.sqlite_repo import (
    AppendOnlyViolation,
    VersionConflictError,
    compute_proposal_hash,
)
from exc_assistant.models.audit import CaseEvent
from exc_assistant.models.exception import ExceptionRecord
from exc_assistant.models.workflow import ExecutionRecord, WorkflowState


def _require_psycopg():
    try:
        import psycopg  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - exercised only without optional extra
        raise RuntimeError(
            "psycopg is not installed. Install optional dependencies "
            "(`pip install 'psycopg[binary]>=3.2'`) or use the SQLite mirror."
        ) from exc
    return psycopg


def normalize_postgres_url(db_url: str) -> str:
    """SQLAlchemy-style URLs use ``postgresql+psycopg://``; psycopg accepts ``postgresql://``."""
    url = db_url.strip()
    for prefix in ("postgresql+psycopg://", "postgres+psycopg://"):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix):]
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def is_postgres_url(db_url: str | None) -> bool:
    if not db_url:
        return False
    lowered = db_url.strip().lower()
    return lowered.startswith(("postgresql://", "postgres://", "postgresql+psycopg://", "postgres+psycopg://"))


def _ensure_schema(conn) -> bool:
    """Create mirror tables/triggers; returns True when the vector extension is available."""
    with conn.cursor() as cur:
        for stmt in POSTGRES_SCHEMA_STATEMENTS:
            cur.execute(stmt)
    conn.commit()
    # pgvector is optional for persistence: attempt it in its own transaction so failures roll back
    # only the extension/runbook_chunks DDL and never the core mirror schema.
    try:
        with conn.cursor() as cur:
            for stmt in POSTGRES_VECTOR_STATEMENTS:
                cur.execute(stmt)
        conn.commit()
    except Exception:
        conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        return cur.fetchone() is not None


class PostgresRepository:
    """PostgreSQL persistence mirror of :class:`SQLiteRepository` (optimistic locking + audit log)."""

    def __init__(self, db_url: str) -> None:
        self._url = normalize_postgres_url(db_url)
        psycopg = _require_psycopg()
        self._psycopg = psycopg
        with closing(psycopg.connect(self._url, connect_timeout=10)) as conn:
            self.vector_enabled = _ensure_schema(conn)

    def _connect(self):
        return self._psycopg.connect(self._url, connect_timeout=10)

    def upsert_exceptions(self, records: list[ExceptionRecord]) -> None:
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            for r in records:
                cur.execute(
                    """
                    INSERT INTO exceptions
                    (exception_id, case_id, category, code, severity, priority_score, status, payload_json)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (exception_id) DO UPDATE SET
                        case_id = EXCLUDED.case_id,
                        category = EXCLUDED.category,
                        code = EXCLUDED.code,
                        severity = EXCLUDED.severity,
                        priority_score = EXCLUDED.priority_score,
                        status = EXCLUDED.status,
                        payload_json = EXCLUDED.payload_json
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
            clauses.append("severity = %s")
            params.append(severity.upper())
        if category:
            clauses.append("category = %s")
            params.append(category.lower())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT payload_json FROM exceptions {where} ORDER BY priority_score DESC, exception_id ASC"
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return [ExceptionRecord.model_validate_json(r[0]) for r in rows]

    def save_case(self, state: WorkflowState, *, expected_version: int | None = None) -> None:
        prop_hash = compute_proposal_hash(state)
        now = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            cur.execute("SELECT version FROM cases WHERE case_id = %s FOR UPDATE", (state.case_id,))
            existing = cur.fetchone()
            if expected_version is not None:
                if existing is None or int(existing[0]) != expected_version:
                    actual = None if existing is None else int(existing[0])
                    raise VersionConflictError(
                        f"Version mismatch for {state.case_id}: expected {expected_version}, actual {actual}"
                    )
            cur.execute(
                """
                INSERT INTO cases (case_id, state, version, proposal_hash, state_json, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (case_id) DO UPDATE SET
                    state = EXCLUDED.state,
                    version = EXCLUDED.version,
                    proposal_hash = EXCLUDED.proposal_hash,
                    state_json = EXCLUDED.state_json,
                    updated_at = EXCLUDED.updated_at
                """,
                (state.case_id, state.state.value, state.version, prop_hash, state.model_dump_json(), now),
            )

    def get_case(self, case_id: str) -> WorkflowState | None:
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute("SELECT state_json FROM cases WHERE case_id = %s", (case_id,))
            row = cur.fetchone()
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
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO case_events
                (event_id, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    ev.event_id, ev.case_id, ev.event_type, ev.actor,
                    json.dumps(ev.payload, sort_keys=True, default=str),
                    ev.model_version, ev.prompt_version, ev.created_at.isoformat(),
                ),
            )
        return ev

    def list_events(self, case_id: str) -> list[CaseEvent]:
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT event_id, case_id, event_type, actor, payload_json, model_version, prompt_version, created_at
                FROM case_events WHERE case_id = %s ORDER BY seq ASC
                """,
                (case_id,),
            )
            rows = cur.fetchall()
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
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT record_json FROM executions WHERE idempotency_key = %s",
                (idempotency_key,),
            )
            row = cur.fetchone()
        return None if row is None else ExecutionRecord.model_validate_json(row[0])

    def save_execution(self, rec: ExecutionRecord) -> ExecutionRecord:
        existing = self.get_execution_by_key(rec.idempotency_key)
        if existing is not None:
            return existing
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO executions
                (execution_id, idempotency_key, case_id, case_version, proposal_hash, template_id, status, record_json, executed_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (idempotency_key) DO NOTHING
                """,
                (
                    rec.execution_id, rec.idempotency_key, rec.case_id, rec.case_version,
                    rec.proposal_hash, rec.template_id.value, rec.status,
                    rec.model_dump_json(), rec.executed_at.isoformat(),
                ),
            )
        return self.get_execution_by_key(rec.idempotency_key) or rec

    def mutate_event_for_test(self, event_id: str, *, delete: bool = False) -> None:
        """Attempt an UPDATE/DELETE on case_events; PostgreSQL triggers must reject it."""
        sql = "DELETE FROM case_events WHERE event_id = %s" if delete else (
            "UPDATE case_events SET actor = 'tampered' WHERE event_id = %s"
        )
        with closing(self._connect()) as conn, conn.cursor() as cur:
            try:
                cur.execute(sql, (event_id,))
                conn.commit()
            except Exception as exc:
                conn.rollback()
                raise AppendOnlyViolation(str(exc)) from exc


class PostgresCheckpointer:
    """PostgreSQL mirror of :class:`SQLiteCheckpointer` (table created by PostgresRepository)."""

    def __init__(self, db_url: str) -> None:
        self._url = normalize_postgres_url(db_url)
        self._psycopg = _require_psycopg()
        PostgresRepository(self._url)  # ensures schema exists

    def _connect(self):
        return self._psycopg.connect(self._url, connect_timeout=10)

    def save(self, state: WorkflowState) -> None:
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO workflow_checkpoints (case_id, version, state, state_json)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (case_id) DO UPDATE SET
                    version = EXCLUDED.version,
                    state = EXCLUDED.state,
                    state_json = EXCLUDED.state_json
                """,
                (state.case_id, state.version, state.state.value, state.model_dump_json()),
            )

    def load(self, case_id: str) -> WorkflowState | None:
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT state_json FROM workflow_checkpoints WHERE case_id = %s",
                (case_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return WorkflowState.model_validate_json(row[0])


class PostgresCustomCaseRepository:
    """PostgreSQL mirror of :class:`CustomCaseRepository` (JSONB payload)."""

    def __init__(self, db_url: str) -> None:
        self._url = normalize_postgres_url(db_url)
        self._psycopg = _require_psycopg()
        PostgresRepository(self._url)  # ensures schema exists

    def _connect(self):
        return self._psycopg.connect(self._url, connect_timeout=10)

    def list_cases(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute("SELECT payload FROM custom_cases ORDER BY case_id")
            rows = cur.fetchall()
        return [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn, conn.cursor() as cur:
            cur.execute("SELECT payload FROM custom_cases WHERE case_id = %s", (case_id,))
            row = cur.fetchone()
        if row is None:
            return None
        return row[0] if isinstance(row[0], dict) else json.loads(row[0])

    def save_case(self, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, sort_keys=True)
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO custom_cases (case_id, payload, created_at, updated_at)
                VALUES (%s, %s::jsonb, %s, %s)
                ON CONFLICT (case_id) DO UPDATE SET
                    payload = EXCLUDED.payload,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    payload["case_id"],
                    raw,
                    payload["created_at"],
                    payload["updated_at"],
                ),
            )

    def delete_case(self, case_id: str) -> bool:
        with closing(self._connect()) as conn, conn, conn.cursor() as cur:
            cur.execute("DELETE FROM custom_cases WHERE case_id = %s", (case_id,))
            return cur.rowcount == 1
