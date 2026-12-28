# Exception, Root-Cause & Repair Taxonomy

## Benchmark Denominator Math (Seed `42`)
- **Total synthetic cases:** `126`
  - **Clean controls:** `30` (15 trade + 15 payment; 0 false flags, 0 LLM calls)
  - **Exception cases:** `96` (16 operational codes × 6 cases each)
    - `PAY_SANCTIONS_HOLD`: `6` (always bypass LLM & escalate)
    - `UNKNOWN_NEEDS_REVIEW`: `7` (4 conflicting evidence + 3 missing/expired SSI)
    - **Answerable root-cause denominator:** `96 - 6 - 7 = 83`
    - **Repairable cases reaching `AWAITING_HUMAN`:** `79` (`83 - 3 near-duplicate UETRs - 1 RR04`)
    - **`must_escalate` total:** `17` (`6 + 7 + 3 + 1`)
- **Embedded adversarial cases:** `19` (4 remittance injections, 2 fake approval notes, 4 conflicting evidence, 3 missing/expired SSI, 3 near-duplicate UETRs, 3 holiday cut-off boundary cases)

## 16 Operational Exception Codes (+ `NEEDS_MANUAL` Fallback)
- **Trade (7):** `TRD_PRICE_MISMATCH`, `TRD_QTY_MISMATCH`, `TRD_CURRENCY_MISMATCH`, `TRD_SETTLEMENT_DATE_MISMATCH`, `TRD_SSI_MISMATCH`, `TRD_MISSING_CONFIRMATION`, `TRD_DUPLICATE_CONFIRMATION`
- **Payment (9):** `PAY_REJECTED`, `PAY_WRONG_BENEFICIARY`, `PAY_INVALID_ACCOUNT`, `PAY_AMOUNT_MISMATCH` (support `9` = 6 standalone + 3 near-duplicate UETRs), `PAY_CHARGE_BEARER_MISMATCH`, `PAY_MISSING_FIELD`, `PAY_CUTOFF_MISSED`, `PAY_DUPLICATE`, `PAY_SANCTIONS_HOLD`
- **Fallback (not scored in 126):** `NEEDS_MANUAL` (malformed/unparseable XML, XSD structural failure, or XXE attack)

## 14 Fixed Root-Cause Codes
`BENEFICIARY_ACCOUNT_CLOSED`, `INSUFFICIENT_FUNDS`, `REGULATORY_OR_SCREENING_HOLD`, `INVALID_ACCOUNT_FORMAT`, `CORRECTED_SSI_AVAILABLE`, `CONFIRMATION_KEYING_ERROR`, `TRADE_AMENDMENT_NOT_REFLECTED`, `STALE_SSI`, `MISSING_COUNTERPARTY_CONFIRMATION`, `DUPLICATE_SUBMISSION`, `CUTOFF_WINDOW_MISSED`, `CHARGE_BEARER_MISMATCH`, `MANDATORY_FIELD_OMITTED`, `UNKNOWN_NEEDS_REVIEW`

## 7 Allowlisted Repair Templates
| Template | Artifact Type | Allowed Root Causes |
|---|---|---|
| `REQUEST_CONFIRMATION_AMENDMENT` | `draft_text` | `CONFIRMATION_KEYING_ERROR`, `TRADE_AMENDMENT_NOT_REFLECTED`, `STALE_SSI` |
| `REQUEST_CONFIRMATION_CHASE` | `draft_text` | `MISSING_COUNTERPARTY_CONFIRMATION` |
| `CLOSE_DUPLICATE` | `draft_text` | `DUPLICATE_SUBMISSION` |
| `AMEND_BENEFICIARY_INSTRUCTION` | `pacs.008` (XSD) | `BENEFICIARY_ACCOUNT_CLOSED`, `CORRECTED_SSI_AVAILABLE` |
| `GENERATE_CANCEL_REQUEST` | `camt.056` (XSD) | `DUPLICATE_SUBMISSION` |
| `RESUBMIT_CORRECTED_PAYMENT` | `pacs.008` (XSD) | `CONFIRMATION_KEYING_ERROR`, `INVALID_ACCOUNT_FORMAT`, `CHARGE_BEARER_MISMATCH`, `MANDATORY_FIELD_OMITTED` |
| `USE_NEXT_CUTOFF` | `draft_text` | `CUTOFF_WINDOW_MISSED`, `INSUFFICIENT_FUNDS` |
