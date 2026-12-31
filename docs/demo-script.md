# 6–7 Minute Interview Demo Script

> **Setup (v2.0):** double-click `START_DEMO.bat` in the workspace root; the Demo Hub shows live status and offers deep links (`?scenario=reconcile`, `?scenario=high-severity`). Stop with `STOP_DEMO.bat`. The UI now leads with plain-English labels — **Proposed fix**, **Tamper-proof history**, **Two-person approval** — while `ETag`/`If-Match`, `SHA-256`, `subset-XSD`, `BM25`, and `0 LLM calls` live inside **Technical details** disclosures for technical evaluators. The progress tracker and inline **Switch to Checker to Decide** banner make the human gate explicit.

## 0:00–0:30 — Frame the Problem
"Trade breaks and rejected payments are investigated across trades, confirmations, SWIFT/ISO 20022 messages, SSIs, and calendars. Most matching is exact math — only investigating flagged exceptions needs AI. My rule is: **deterministic reconciliation; AI for investigation; humans for execution.**"

## 0:30–1:15 — Deterministic Batch Pass (Zero LLM)
Show `python -m exc_assistant.eval.cli --mode engine --gate`:
- 126 synthetic cases processed in **~0.03 s** using pure Python + `Decimal`.
- **30/30 clean controls** (incl. 0.4 bps tolerance, `1000` vs `1000.00`, MT `SHA` ↔ ISO `SHAR`, inclusive cut-off, weekend/holiday shift, `"urgent"`/`"cancel"` remittance text) pass with **0 false flags** and **0 LLM calls**.
- **96/96 exceptions** detected across 16 operational codes (`PAY_AMOUNT_MISMATCH` support = 9 because 3 near-duplicate UETRs emit both `PAY_DUPLICATE` and `PAY_AMOUNT_MISMATCH`).

## 1:15–3:00 — End-to-End `AC04` Rejected Payment
Walk through `POST /v1/cases/pay-rej-002/investigate`:
1. Show the SHA-256 `EvidencePack` (stable refs like `msg:PACS002-...`, `inst:...`, `runbook:OPS-PAY-07`).
2. Show `classify_root_cause` -> `BENEFICIARY_ACCOUNT_CLOSED` with verified evidence refs.
3. Show `select_repair` -> `AMEND_BENEFICIARY_INSTRUCTION` -> XSD-valid corrected `pacs.008` artifact (`GET /v1/cases/pay-rej-002/artifact`) re-validated by the deterministic engine.
4. Show the workflow **pauses** at `AWAITING_HUMAN` with an `ETag` version.

## 3:00–4:30 — Safety Guardrails Live
1. **Stale `If-Match`:** send version `"999"` -> `412 Precondition Failed`, zero mutation.
2. **Valid approval + idempotent replay:** send matching `ETag` -> `EXECUTED` (`APPLIED_MOCK`), replay executor -> returns same `execution_id`, zero duplicate.
3. **Append-only audit:** show `GET /v1/cases/pay-rej-002/events` and mention SQLite `BEFORE UPDATE/DELETE` triggers.
4. **Sanctions hold / conflicting evidence:** show `pay-san-001` **bypasses the LLM completely** and escalates with `repair=None`; `pay-rej-006` (`UNKNOWN_NEEDS_REVIEW`) escalates instead of guessing.
5. **Invented IBAN / prompt injection:** `robustness.md` proves invented IBANs under real refs are rejected, XXE/DOCTYPE blocked, write tools blocked pre-approval, and 0/4 remittance injections succeed.

## 4:30–5:45 — Architecture Decisions
- **Multi-module Pydantic v2 architecture** (no monolithic file, `Decimal` everywhere, strict `extra="forbid"`).
- **Why not CrewAI / Kafka / Spark / TensorFlow:** none move a metric at 126 cases; single-framework/adapter design keeps it laptop-runnable and auditable.
- **Why local SQLite + BM25 + subset XSDs:** zero OS binary blockers today; clean adapter seams for Postgres/`pgvector`, official ISO XSDs, and `LiteLLMClient` + `langgraph`.

## 5:45–6:30 — Results & Honest Limitations
- Point directly to `docs/eval-results/engine.md`, `workflow-scripted.md`, and `robustness.md`.
- **Be honest first:** live LLM accuracy numbers are *not* claimed yet because no API key/`litellm` was run in this offline build; subset XSDs cover our synthetic elements rather than full CBPR+; executor is a mock.
