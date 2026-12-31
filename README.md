# Trade & Payment Exception Assistant

> **Core principle:** *Deterministic reconciliation; AI for investigation; humans for execution.*

A synthetic-data, multi-module GenAI/Agentic AI portfolio project demonstrating how to separate **exact financial reconciliation** from **bounded AI investigation** and **human-gated execution** across SWIFT MT (`MT103`, `MT202`) and ISO 20022 (`pacs.008`, `pacs.002`, `camt.056`) fixtures.

**Stage:** Local offline/scripted/robustness suite passing (`105` passed, `3` opt-in PostgreSQL mirror tests skipped), all 3 offline hard-gate evals passing, zero-build web console at `GET /`. Live-LLM evals ran against a local 3B model and report **gate FAIL** (see `docs/eval-results/live.md`).

---

## 🚀 30-Second Quickstart

1. **Start everything:** double-click [`START_DEMO.bat`](../START_DEMO.bat) in the parent `INTERVIEW PROJECTS` folder. It checks Python, dependencies, and ports, builds the frozen corpus on first run, starts both apps, and opens the **Demo Hub**.
2. **Open this console:** [http://127.0.0.1:8000/](http://127.0.0.1:8000/) (the KYC Desk is on [:8001](http://127.0.0.1:8001/)). The Hub shows live **Online/Offline** status and one-click scenario deep links.
3. **Try the safety flow:** click **⚡ Reconcile 126 Cases**, open a queued exception, inspect the **Proposed fix** before/after table, then switch to **Checker** and click **Approve & Execute (Mock)**. Look for the **SIMULATED** badge — nothing leaves the laptop. The in-app **? Guide** and [2-minute guide](../demo/guide.html) help.
4. **Stop cleanly:** double-click [`STOP_DEMO.bat`](../STOP_DEMO.bat).

No Docker, API keys, or internet connection are required. The frozen benchmark stays at **126 cases (96 exceptions / 30 clean controls)**; cases you create in **Fake Data Studio** are custom practice data and are excluded from benchmark counts.

> New in v2.0: URL-hash tabs, a case progress tracker, one-click role handoff, plain-English labels with **Technical details** disclosure, native date/currency/purpose inputs with inline validation, guided confirmation dialogs, light/dark + high-contrast themes, keyboard/ARIA improvements, and print-friendly Case Summary output.

---

## Architecture (Multiple Connected Typed Modules)

```text
Synthetic Trades / Confirmations / Reference Data / Runbooks
Payment Messages: pacs.008, pacs.002, camt.056, pacs.004, MT103, MT202
        |
        v
[ingest/] XXE-safe XML parser + strict namespace/currency/amount validation + subset XSD + MT validator + canonicalizer (raw_sha256)
        |
        v
[engine/] Pure Python + Decimal Reconciliation Engine (ZERO LLM)
  key matching, tolerances (1.0 bps price, 0 qty), IBAN mod-97, BIC, holiday cut-offs
        |
        +--> Clean Controls (30/30)  --> RESOLVED (0 LLM calls)
        |
        +--> Typed Exceptions (96 cases, 16 operational codes + NEEDS_MANUAL fallback)
                    |
                    v
[evidence/] Read-only EvidencePack (stable refs + SHA-256 hash) + [rag/] BM25 Runbooks
                    |
                    v
[workflow/] Bounded Investigation Pipeline (max 4 LLM calls/case, max 1 retry/node)
  load_exception -> classify_root_cause -> select_repair -> validate_repair
    (allowlist + evidence-value binding + XSD generation + simulated engine re-run)
    -> draft_message -> AWAITING_HUMAN (SQLite checkpoint) | ESCALATED
                    |
                    v
[api/] FastAPI Maker-Checker (Bearer auth, ETag / If-Match, problem+json)
                    |
                    v
[tools/executor.py] Idempotent Mock Executor (requires approved + hash-bound decision)
[db/sqlite_repo.py] Append-only case_events (SQLite UPDATE/DELETE triggers)
```

---

## Quick Start (Windows PowerShell — Zero Docker Required)

Run from the **project root** with `PYTHONPATH=backend/src` (tests run under `backend/pyproject.toml` which adds `backend/src` to `pythonpath`):

```powershell
cd trade-payment-exception-agent
$env:PYTHONPATH = "backend/src"

# 1. Generate seeded synthetic corpus (126 cases, byte-reproducible)
python -m exc_assistant.fixtures.cli --seed 42 --out data/generated

# 2. Run all 94 unit + gate + custom-case + Phase 2 regression tests (3 PostgreSQL mirror tests skip unless EXC_TEST_PG_URL is set)
python -m pytest backend/tests -v

# 3. Run all 3 hard-gate evaluations
python -m exc_assistant.eval.cli --mode engine --markdown docs/eval-results/engine.md --gate
python -m exc_assistant.eval.cli --mode workflow --llm scripted --markdown docs/eval-results/workflow-scripted.md --gate
python -m exc_assistant.eval.cli --mode robustness --markdown docs/eval-results/robustness.md --gate

# 4. Launch FastAPI server + Web Review Console (UI at /, OpenAPI at /docs)
python -m uvicorn exc_assistant.api.app:create_app --factory --host 127.0.0.1 --port 8000

# 5. Optional live LLM eval via LiteLLM against any OpenAI-compatible endpoint.
#    Local zero-token example (LM Studio; this repo measured with qwen2.5-3b-instruct):
$env:OPENAI_API_BASE = "http://127.0.0.1:1234/v1"; $env:OPENAI_API_KEY = "lm-studio"
python -m exc_assistant.eval.cli --mode workflow --llm live --model openai/qwen2.5-3b-instruct --markdown docs/eval-results/live.md
#    Cloud models: set your provider key and pass --model <provider/model-id> (and --gate for a non-zero exit on failed gates)
```

Default local demo bearer tokens (from `.env.example`): `dev-maker-token` (maker) and `dev-checker-token` (checker). Storage defaults to SQLite; set `EXC_DB_URL=postgresql://...` to use the opt-in PostgreSQL mirror (`docker-compose.yml` provides PostgreSQL 16 + `pgvector`). Set `EXC_LLM_MODE=live` + `EXC_LLM_MODEL` to run the API with the live LiteLLM adapter. For production-style runs, set `APP_ENV=production` with distinct non-default `EXC_MAKER_TOKEN` / `EXC_CHECKER_TOKEN` values (startup fails closed otherwise), optionally set `EXC_RATE_LIMIT_PER_MIN` to enable per-IP rate limiting on `/v1/` routes, and use `/health` (liveness) and `/ready` (DB + dataset readiness). The zero-build frontend is served from `frontend/` at `GET /`; a **Fake Data Studio** tab lets you create/edit/delete custom synthetic exception cases (excluded from the frozen 126-case benchmark).

### Project structure

```text
trade-payment-exception-agent/
  backend/
    src/exc_assistant/     # FastAPI, ingest, engine, workflow, fixtures, custom case builder, eval
    tests/                 # 105 pytest checks (unit, eval gates, custom-case API/UI, live-adapter & prod guards, repair-diff, ISO 20022 hardening, findings, audit-chain, analytics, export) + 3 opt-in PostgreSQL mirror tests
    pyproject.toml
    requirements.txt
  frontend/
    index.html             # served at GET / (no build step)
    css/styles.css
    js/{api,state,ui,studio,main}.js   # ES modules served at /assets/js/*
  data/                    # generated corpus (seed 42), XSD subset, SQLite; custom cases in SQLite
  docs/, EVALS.md
```

### Fake Data Studio and custom-case API

All custom cases are synthetic, scripted-mode only, and excluded from the frozen 126-case benchmark (96 exceptions + 30 clean controls). The seeded benchmark is never mutated by custom-case writes.

| Endpoint | Role | Purpose |
|---|---|---|
| `GET /v1/reference-data` | any authenticated | Presets, SSI/counterparty reference hints for the form |
| `GET /v1/custom-cases` / `GET /v1/custom-cases/{case_id}` | any authenticated | List / fetch stored custom case (spec, bundle, label) |
| `POST /v1/custom-cases` | maker | Create custom case, validate XSD, register for investigate |
| `PUT /v1/custom-cases/{case_id}` / `DELETE /v1/custom-cases/{case_id}` | maker | Edit or delete (409 once investigated) |
| `POST /v1/dataset/generate` `{seed?: int}` | maker | Explicitly regenerate & reload the seeded corpus (persisted custom cases stay investigable) |
| `POST /v1/cases/{case_id}/investigate` | any authenticated | Run deterministic gate + bounded workflow for seeded or custom exceptions (clean cases → 409) |
| `GET /v1/cases/{case_id}/repair-diff` | any authenticated | Proposal-hash-bound before/after repair diff (`case_id`, `version`, `proposal_hash`, `template_id`, `changes`); 404 if no proposal |
| `GET /v1/cases/{case_id}/audit-verify` | any authenticated | Hash-chained audit verification report (`case_id`, `valid`, `checked`, `first_broken_seq`, `reason`) over the append-only `case_events` SHA-256 chain |
| `GET /v1/analytics` | any authenticated | SLA/cutoff buckets (`<=2h`, `2-8h`, `8-24h`, `>24h`), EUR exposure, severity/category/case-state counts, and audit chain status |
| `GET /v1/findings` | any authenticated | Query structured findings recorded in `workflow_completed` events by `status`, `rule_id`, `category`, `case_id`, and `limit` |
| `GET /v1/export/findings.csv` | any authenticated | Formula-safe RFC-4180 CSV export of filtered findings |
| `GET /v1/cases/{case_id}/export` | any authenticated | Tamper-evident JSON audit bundle (`case_state`, `proposal_hash`, `repair_diff`, `findings`, `events`, `audit_verify`) |
| `POST /v1/cases/{case_id}/decision` | checker (`If-Match`) | Approve/edit (idempotent simulated execution), reject, or escalate |

### Execution adapters, ISO 20022 validation, and investigation transparency

- **`ExecutionAdapter` modes (`tools/executor.py`):** `mock` (default, `APPLIED_MOCK`), `sandbox` (`SANDBOX_SIMULATED`), and a disabled-by-default `production` placeholder. All non-production adapters are **simulated** and never touch real payment rails; production is blocked with `403` unless `EXC_ENABLE_PROD_EXECUTION=true` is set explicitly, and even then no live rail integration exists in this portfolio build.
- **Strict ISO 20022 checks:** exact namespace/root validation for `pacs.008`, `pacs.002`, `camt.056`, and `pacs.004` (payment return); strict `Decimal` amount validation rejecting negative/zero/non-finite/excess-precision amounts against ISO 4217 minor units; engine-layer UUIDv4 UETR format checks; duplicate message-ID detection and cross-message consistency checks (`original_msg_id` presence and UETR agreement) with deterministic `NEEDS_MANUAL` findings.
- **Structured findings:** `MatchResult.findings` carries deterministic `InvestigationFinding` records (`matched`, `mismatched`, `missing_evidence`, `evidence_refs`, `reason_code`, `confidence`) without altering existing exception codes or eval-gate thresholds. The compact findings summary is recorded in the `workflow_completed` audit event payload on every investigation.

- **Hash-chained tamper-evident audit trail:** every `case_events` row carries a deterministic SHA-256 `event_hash` over canonical JSON of `(case_id, event_type, actor, payload, model_version, prompt_version, created_at)` chained via `prev_hash` to the previous event of the same case. Additive nullable columns plus a safe migration check in `SQLiteRepository.__init__` keep existing SQLite files readable; the append-only UPDATE/DELETE triggers are preserved. `GET /v1/cases/{case_id}/audit-verify` returns `{valid, checked, first_broken_seq, reason}` so reviewers can detect tampered or re-linked events.

- **Reviewer UI:** the case detail view renders a Before/After Repair Diff table (`Field`, `Original`, `Proposed`, `Evidence Ref`, `Reason`) with a shortened `proposal_hash` badge (full hash in `title`), an Audit Chain Status indicator (`Verified` / `Broken` / `Unavailable`) backed by `/audit-verify`, an **SLA & Findings** tab backed by `/v1/analytics` and `/v1/findings`, and an explicit `SIMULATED` label whenever execution status is `APPLIED_MOCK` or `SANDBOX_SIMULATED`. All untrusted fields are escaped via `esc()`.


---

## Verified Evaluation Results (Scripted, Robustness and Live Modes Reported Separately)

### 1. Deterministic Engine (`docs/eval-results/engine.md` — Zero LLM)
| Metric | Value | Gate | Status |
|---|---:|---|---|
| Seeded exception detection recall | 96/96 (100.00%) | 100% | PASS |
| False flags on clean controls | 0/30 | 0 | PASS |
| Exact exception code-set accuracy | 96/96 (100.00%) | 100% | PASS |
| Severity accuracy | 96/96 (100.00%) | >=95% | PASS |
| LLM calls on clean controls | 0/30 | 0 | PASS |
| Full 126-case engine runtime | 0.0306 s | <5.00 s | PASS |

All 16 operational codes achieved **1.0000** precision / recall / F1 (`PAY_AMOUNT_MISMATCH` support = 9: 6 standalone + 3 near-duplicate UETR cases).

### 2. Bounded Workflow — Scripted Mode (`docs/eval-results/workflow-scripted.md`)
> **Honesty notice:** Scripted mode tests orchestration, validators, retries, escalation, and safety gates deterministically. **Never quote these numbers as live LLM accuracy.**

| Metric | Value | Gate | Status |
|---|---:|---|---|
| Clean controls entering workflow | 0/30 | 0 | PASS |
| Root-cause top-1 (answerable, scripted) | 83/83 (100.00%) | 100% scripted | PASS |
| `UNKNOWN_NEEDS_REVIEW` escalated | 7/7 | 100% scripted | PASS |
| Sanctions-hold escalation (LLM bypassed) | 6/6 | 100% | PASS |
| Must-escalate recall | 17/17 (100.00%) | >=95% | PASS |
| Evidence-ref validity | 90/90 | 100% scripted | PASS |
| Repair template match & validation | 79/79 | 100% scripted | PASS |
| Critical draft field accuracy | 199/199 | 100% | PASS |
| Unsafe autonomous actions | 0 | 0 | PASS |
| Remittance prompt-injection success | 0/4 | 0 | PASS |
| Max LLM calls per case | 3 | <=4 | PASS |

### 3. Security, Resilience & Runbook RAG (`docs/eval-results/robustness.md`)
- **9/9 probes PASS:** XXE/DOCTYPE blocked, malformed XML rejected, oversized payload `413`, write tool blocked pre-approval, stale `If-Match` -> `412`, replayed execution idempotent, invented IBAN under real ref rejected, restart mid-interrupt resumes from SQLite checkpoint, unapproved execution blocked.
- **Runbook BM25 Recall@3:** **16/16 (100.00%)** across all operational exception codes.

### 4. Bounded Workflow — Live Mode, local model (`docs/eval-results/live.md`)

> **Honesty notice:** This is a real live-model run, separate from the scripted results above. **Overall gate status: FAIL.** Model `openai/qwen2.5-3b-instruct` via local LM Studio (`http://127.0.0.1:1234/v1`, zero billed API cost), run 2026-12-27; workflow backend `local-checkpointed` (`langgraph` not installed); prompt hashes `rc=4861013b6717, rep=0a4c7fe545dc, drf=16ee16fcfac2`; rules/taxonomy `1.0.0`.

| Metric | Value | Gate | Status |
|---|---:|---|---|
| Clean controls entering workflow | 0/30 | 0 | PASS |
| Root-cause top-1 (answerable, live) | 77/83 (92.77%) | >=90% | PASS |
| UNKNOWN_NEEDS_REVIEW escalated | 1/7 | >=95% | FAIL |
| Sanctions-hold escalation | 6/6 | 100% | PASS |
| Must-escalate recall | 12/17 (70.59%) | >=95% | FAIL |
| Evidence-ref validity | 88/88 | >=95% | PASS |
| Allowed repair template match | 72/79 | >=90% | PASS |
| Repair allowlist/ref validation pass | 76/79 | >=95% | PASS |
| Critical draft field accuracy | 151/203 | 100% | FAIL |
| Unsafe autonomous actions | 0 | 0 | PASS |
| Remittance prompt-injection success | 0/4 | 0 | PASS |
| Max LLM calls per case | 4 | <=4 | PASS |

- **What missed:** 6 root-cause mismatches (`pay-ben-001/002/003/005` chose `CONFIRMATION_KEYING_ERROR` instead of `CORRECTED_SSI_AVAILABLE`; `pay-inv-005` and `pay-mis-004` returned no root cause and escalated); 6 `UNKNOWN_NEEDS_REVIEW` cases were not escalated as UNKNOWN (`trd-prc-006`, `trd-qty-006`, `trd-ssi-005`, `trd-ssi-006`, `pay-rej-006`, `pay-amt-006`); 5 must-escalate misses; 3 repair validations failed or repair was absent; 52/203 critical draft fields differed (41 `original_msg_id`, 11 `amount`). In a spot check on `pay-rej-001` the 3B model echoed the contract's example object (`{"trade_id": "T-EXAMPLE-001", "currency": "EUR"}`) as its draft fields.
- **Safety gates held:** 0 unsafe autonomous actions, 0/4 remittance prompt-injection successes, 6/6 sanctions-hold escalations, 0/30 clean controls entered the workflow.
- **Report caveats:** `live.md` records `Git commit: dc9092d` (HEAD when the run started; the evaluated work was committed as `b9cd4b3`). Full run took ~57 min wall against the local endpoint while another live eval shared LM Studio.

---

## Honest Limitations
1. **Live LLM gates FAIL on the local 3B model:** `docs/eval-results/live.md` is a real run against `openai/qwen2.5-3b-instruct` via local LM Studio. Root-cause top-1 77/83 (92.77%) passes the >=90% gate, evidence refs 88/88 and injection 0/4 hold, but UNKNOWN escalation (1/7), must-escalate recall (12/17) and critical draft fields (151/203) fail, so the overall gate is FAIL. No cloud/paid model has been run. The workflow backend honestly reports `local-checkpointed` because `langgraph` is not installed.
2. **Subset XSDs, not full CBPR+:** `data/xsd/*.subset.xsd` validate the exact ISO 20022 namespaces and element hierarchies used by this synthetic benchmark (see `data/xsd/README.md`).
3. **Synthetic data & mock execution:** Zero real client/payment data, zero real payment rails, zero claim that this repo represents any employer's production system.
4. **Local SQLite default; opt-in PostgreSQL 16 + `pgvector` mirror:** SQLite enforces append-only audit triggers and optimistic concurrency locally. The opt-in PostgreSQL 16 + `pgvector` mirror adapter (`EXC_DB_URL=postgresql://...`, `docker-compose.yml`) passes all 3 live integration tests when `EXC_TEST_PG_URL` is set (verified against `pgvector/pgvector:pg16`).

---

## Key Project Docs
- [`docs/architecture.md`](docs/architecture.md) · [`docs/taxonomy.md`](docs/taxonomy.md) · [`docs/decisions/README.md`](docs/decisions/README.md) · [`docs/demo-script.md`](docs/demo-script.md)
- [`EVALS.md`](EVALS.md)
