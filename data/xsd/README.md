# Structural Subset XSDs — Scope & Honesty Notice

This directory holds **versioned structural subset XSDs** used by `exc_assistant.ingest.xsd_validator`:

- `pacs.008.001.08.subset.xsd` — FI-to-FI Customer Credit Transfer (`urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08`)
- `pacs.002.001.10.subset.xsd` — Payment Status Report (`urn:iso:std:iso:20022:tech:xsd:pacs.002.001.10`)
- `camt.056.001.08.subset.xsd` — FI-to-FI Payment Cancellation Request (`urn:iso:std:iso:20022:tech:xsd:camt.056.001.08`)
- `pacs.004.001.11.subset.xsd` — Payment Return (`urn:iso:std:iso:20022:tech:xsd:pacs.004.001.11`)

## Important Limitations (Documented Honestly)
1. These schemas validate the **exact subset of elements, namespaces, and cardinalities** used by this synthetic benchmark. They are **NOT** the full official ISO 20022 / CBPR+ XSDs.
2. IBAN mod-97 checksums and BIC regex validation are intentionally performed in `exc_assistant.engine.validators` rather than as XSD string patterns, so malformed checksums surface as typed `PAY_INVALID_ACCOUNT` exceptions instead of parse errors.
3. To validate against official ISO 20022 schemas in an environment where you supply them, place them under `data/xsd/official/` and configure `EXC_XSD_DIR`.
