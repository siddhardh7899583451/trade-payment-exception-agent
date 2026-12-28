"""PostgreSQL mirror schema (parity with SQLite) with append-only audit triggers.

The optional ``vector`` extension/table mirrors the ``pgvector/pgvector:pg16``
Docker Compose image. When the extension is unavailable the mirror still works
for persistence; runbook retrieval stays BM25 unless a pgvector adapter is used.
"""

POSTGRES_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS exceptions (
        exception_id TEXT PRIMARY KEY,
        case_id TEXT NOT NULL,
        category TEXT NOT NULL,
        code TEXT NOT NULL,
        severity TEXT NOT NULL,
        priority_score INTEGER NOT NULL,
        status TEXT NOT NULL,
        payload_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cases (
        case_id TEXT PRIMARY KEY,
        state TEXT NOT NULL,
        version INTEGER NOT NULL,
        proposal_hash TEXT NOT NULL DEFAULT '',
        state_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS executions (
        execution_id TEXT PRIMARY KEY,
        idempotency_key TEXT NOT NULL UNIQUE,
        case_id TEXT NOT NULL,
        case_version INTEGER NOT NULL,
        proposal_hash TEXT NOT NULL,
        template_id TEXT NOT NULL,
        status TEXT NOT NULL,
        record_json TEXT NOT NULL,
        executed_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS case_events (
        seq BIGSERIAL PRIMARY KEY,
        event_id TEXT NOT NULL UNIQUE,
        case_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        actor TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        model_version TEXT,
        prompt_version TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE OR REPLACE FUNCTION exc_forbid_case_events_mutation() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'case_events is append-only: % forbidden', TG_OP;
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS trg_case_events_no_update ON case_events",
    """
    CREATE TRIGGER trg_case_events_no_update
    BEFORE UPDATE ON case_events
    FOR EACH ROW EXECUTE FUNCTION exc_forbid_case_events_mutation()
    """,
    "DROP TRIGGER IF EXISTS trg_case_events_no_delete ON case_events",
    """
    CREATE TRIGGER trg_case_events_no_delete
    BEFORE DELETE ON case_events
    FOR EACH ROW EXECUTE FUNCTION exc_forbid_case_events_mutation()
    """,
    """
    CREATE TABLE IF NOT EXISTS workflow_checkpoints (
        case_id TEXT PRIMARY KEY,
        version INTEGER NOT NULL,
        state TEXT NOT NULL,
        state_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS custom_cases (
        case_id TEXT PRIMARY KEY,
        payload JSONB NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
)

POSTGRES_VECTOR_STATEMENTS: tuple[str, ...] = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    """
    CREATE TABLE IF NOT EXISTS runbook_chunks (
        section_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        applicable_codes TEXT[] NOT NULL DEFAULT '{}',
        text TEXT NOT NULL,
        embedding vector(768)
    )
    """,
)
