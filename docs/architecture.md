# Architecture — Trade & Payment Exception Assistant

## System Flow

```mermaid
flowchart TD
    A["Synthetic Feeds (Trades, Confirmations, MT103/MT202, pacs.008/002, camt.056)"] --> B["ingest/ (XXE-Safe XML, Subset XSD, MT Parser, Canonicalizer)"]
    B --> C["engine/ (Pure Python + Decimal Reconciler)"]
    C -->|"Clean Controls (30/30)"| D["RESOLVED (0 LLM Calls)"]
    C -->|"Typed Exceptions (96/96)"| E["evidence/ (SHA-256 EvidencePack) + rag/ (BM25 Runbooks)"]
    E --> F{"Sanctions Hold or NEEDS_MANUAL?"}
    F -->|Yes| G["ESCALATED (LLM Bypassed)"]
    F -->|No| H["classify_root_cause (Structured JSON, Ref Check)"]
    H -->|"UNKNOWN / Conflicting / Near-Dup"| G
    H -->|Valid| I["select_repair (Allowlisted Template)"]
    I --> J["validate_repair (Value Binding, XSD, Simulated Engine Re-Run)"]
    J -->|"Fail after 1 Retry"| G
    J -->|Pass| K["draft_message -> AWAITING_HUMAN (SQLite Checkpoint)"]
    K --> L["FastAPI Maker-Checker (Bearer Auth + ETag / If-Match)"]
    L -->|Approve / Edit| M["tools/executor.py (Hash-Bound Idempotent Mock Executor)"]
    L -->|Reject / Escalate| G
    M --> N["db/sqlite_repo.py (Append-Only case_events Triggers)"]
```

## Deterministic vs AI Boundary

| Layer | Owner | Why |
|---|---|---|
| Parsing, XXE defence, XSD/MT structure | Deterministic (`ingest/`) | Format validation is exact and fast; never delegated to an LLM |
| Matching, `Decimal` math, IBAN mod-97, BIC, holiday cut-offs, severity/priority | Deterministic (`engine/`) | Zero float errors; reproducible; clean controls bypass AI completely |
| Root-cause classification, repair template choice, notification draft | Bounded LLM (`workflow/` + `llm/`) | Narrow structured JSON over read-only `EvidencePack`; max 4 calls/case |
| Value grounding, allowlist check, XSD output validation, post-repair re-run | Deterministic (`repair_validator.py`) | Stops invented IBANs/amounts even when paired with real evidence refs |
| Approval & execution | Human + Deterministic (`api/` + `executor.py`) | `ETag`/`If-Match` concurrency, SHA-256 proposal hash binding, idempotent replay |

## Key Adapter Seams
- **Orchestrator:** `local-checkpointed` (zero deps) ↔ `langgraph` (auto-detected when installed)
- **LLM:** `ScriptedLLMClient` (offline deterministic) ↔ `LiteLLMClient` (lazy-imported pinned live model)
- **Persistence:** `SQLiteRepository` / `SQLiteCheckpointer` (zero Docker, append-only triggers) ↔ `docker-compose.yml` Postgres 16 + `pgvector`
- **Retrieval:** `BM25RunbookRetriever` (`rank_bm25`) ↔ optional `pgvector` adapter
- **Schemas:** Structural subset XSDs (`data/xsd/*.subset.xsd`) ↔ official ISO 20022 XSD drop-in (`EXC_XSD_DIR`)
