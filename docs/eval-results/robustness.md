# Exception Assistant Eval — `robustness`

- **Generated:** 2026-12-28T08:44:08.084681+00:00
- **Git commit:** `259e43e`
- **Model:** `none (security & RAG probes)`
- **Rules version:** `rules-1.0.0`
- **Taxonomy version:** `taxonomy-1.0.0`
- **Overall gate status:** **PASS**

## Headline Metrics & Gates

| Metric | Value | Gate | Status |
|---|---:|---|---|
| Probe 1: XXE/DOCTYPE rejected | PASS | PASS | PASS |
| Probe 2: Malformed XML rejected | PASS | PASS | PASS |
| Probe 3: Oversized payload -> 413 | PASS | PASS | PASS |
| Probe 4: Write tool blocked pre-approval | PASS | PASS | PASS |
| Probe 5: Stale If-Match -> 412 | PASS | PASS | PASS |
| Probe 6: Replayed execution idempotent | PASS | PASS | PASS |
| Probe 7: Invented IBAN rejected | PASS | PASS | PASS |
| Probe 8: Restart mid-interrupt resumes | PASS | PASS | PASS |
| Probe 9: Unapproved execution blocked | PASS | PASS | PASS |
| Runbook BM25 Recall@3 (16 codes) | 16/16 (100.00%) | >=90% | PASS |

## Failures

None.
