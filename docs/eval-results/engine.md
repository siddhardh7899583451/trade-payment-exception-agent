# Exception Assistant Eval — `engine`

- **Generated:** 2026-12-28T08:44:05.237775+00:00
- **Git commit:** `259e43e`
- **Model:** `none (deterministic engine)`
- **Rules version:** `rules-1.0.0`
- **Taxonomy version:** `taxonomy-1.0.0`
- **Overall gate status:** **PASS**

## Headline Metrics & Gates

| Metric | Value | Gate | Status |
|---|---:|---|---|
| Seeded exception detection recall | 96/96 (100.00%) | 100% | PASS |
| False flags on clean controls | 0/30 | 0 | PASS |
| Exact exception code-set accuracy | 96/96 (100.00%) | 100% | PASS |
| Severity accuracy | 96/96 (100.00%) | >=95% | PASS |
| LLM calls on clean controls | 0/30 | 0 | PASS |
| Full 126-case engine runtime | 0.0317 s | <5.00 s | PASS |

## Per-Code Breakdown

| Code | Support | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `TRD_PRICE_MISMATCH` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `TRD_QTY_MISMATCH` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `TRD_CURRENCY_MISMATCH` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `TRD_SETTLEMENT_DATE_MISMATCH` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `TRD_SSI_MISMATCH` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `TRD_MISSING_CONFIRMATION` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `TRD_DUPLICATE_CONFIRMATION` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_REJECTED` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_WRONG_BENEFICIARY` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_INVALID_ACCOUNT` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_AMOUNT_MISMATCH` | 9 | 9 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_CHARGE_BEARER_MISMATCH` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_MISSING_FIELD` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_CUTOFF_MISSED` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_DUPLICATE` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `PAY_SANCTIONS_HOLD` | 6 | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |

## Failures

None.
