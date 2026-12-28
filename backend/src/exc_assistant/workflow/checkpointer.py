"""Durable checkpointers for workflow state (zero-Docker SQLite + in-memory for tests)."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Protocol

from exc_assistant.models.workflow import WorkflowState


class WorkflowCheckpointer(Protocol):
    def save(self, state: WorkflowState) -> None: ...
    def load(self, case_id: str) -> WorkflowState | None: ...


class InMemoryCheckpointer:
    def __init__(self) -> None:
        self._store: dict[str, WorkflowState] = {}

    def save(self, state: WorkflowState) -> None:
        self._store[state.case_id] = state

    def load(self, case_id: str) -> WorkflowState | None:
        return self._store.get(case_id)


class SQLiteCheckpointer:
    """Persists serialized Pydantic WorkflowState after every node (survives restart)."""

    def __init__(self, db_path: Path | str = Path("data/exc_assistant.db")) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workflow_checkpoints (
                    case_id TEXT PRIMARY KEY,
                    version INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    state_json TEXT NOT NULL
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self._db_path))

    def save(self, state: WorkflowState) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO workflow_checkpoints (case_id, version, state, state_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(case_id) DO UPDATE SET
                    version = excluded.version,
                    state = excluded.state,
                    state_json = excluded.state_json
                """,
                (state.case_id, state.version, state.state.value, state.model_dump_json()),
            )

    def load(self, case_id: str) -> WorkflowState | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT state_json FROM workflow_checkpoints WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        if row is None:
            return None
        return WorkflowState.model_validate_json(row[0])
