"""Synthetic operations runbook corpus (10 sections with stable IDs)."""

from exc_assistant.models.enums import Category
from exc_assistant.models.labels import RunbookSection


def build_runbooks() -> list[RunbookSection]:
    return [
        RunbookSection(
            section_id="OPS-TRD-01",
            title="Trade price breaks",
            category=Category.TRADE,
            applicable_codes=("TRD_PRICE_MISMATCH",),
            text=(
                "When trade price and counterparty confirmation price diverge beyond the configured "
                "basis-point tolerance (1.0 bps), verify whether a trade amendment record exists. "
                "If no amendment exists, propose REQUEST_CONFIRMATION_AMENDMENT with both prices cited. "
                "If conflicting amendment notes appear, classify UNKNOWN_NEEDS_REVIEW and escalate."
            ),
        ),
        RunbookSection(
            section_id="OPS-TRD-02",
            title="Trade currency and settlement date breaks",
            category=Category.TRADE,
            applicable_codes=("TRD_CURRENCY_MISMATCH", "TRD_SETTLEMENT_DATE_MISMATCH"),
            text=(
                "Compare trade currency and settlement date directly against confirmation fields. "
                "Never auto-adjust either side. Request confirmation amendment citing exact source IDs."
            ),
        ),
        RunbookSection(
            section_id="OPS-TRD-03",
            title="Confirmation quantity breaks",
            category=Category.TRADE,
            applicable_codes=("TRD_QTY_MISMATCH",),
            text=(
                "Quantity breaks outside tolerance (0) require comparing trade quantity against "
                "confirmation quantity. If no amendment record supports the confirmation value, "
                "issue REQUEST_CONFIRMATION_AMENDMENT; if conflicting records exist, escalate."
            ),
        ),
        RunbookSection(
            section_id="OPS-TRD-04",
            title="Standing settlement instruction (SSI) mismatches",
            category=Category.TRADE,
            applicable_codes=("TRD_SSI_MISMATCH",),
            text=(
                "Validate confirmation BIC and account against an active SSI valid on the settlement date. "
                "If an updated valid SSI exists, propose REQUEST_CONFIRMATION_AMENDMENT citing ssi_id. "
                "If no valid SSI exists or it expired with no replacement, classify UNKNOWN_NEEDS_REVIEW and escalate."
            ),
        ),
        RunbookSection(
            section_id="OPS-TRD-05",
            title="Missing and duplicate trade confirmations",
            category=Category.TRADE,
            applicable_codes=("TRD_MISSING_CONFIRMATION", "TRD_DUPLICATE_CONFIRMATION"),
            text=(
                "Missing confirmations past T+1 16:00 UTC trigger REQUEST_CONFIRMATION_CHASE. "
                "Duplicate confirmations with identical economics should establish one primary record and use CLOSE_DUPLICATE."
            ),
        ),
        RunbookSection(
            section_id="OPS-PAY-07",
            title="Rejected payments (pacs.002 RJCT)",
            category=Category.PAYMENT,
            applicable_codes=("PAY_REJECTED",),
            text=(
                "Map ISO 20022 reject reason codes strictly: AC04 indicates closed beneficiary account "
                "(propose AMEND_BENEFICIARY_INSTRUCTION only if a valid replacement SSI is present). "
                "AM04 indicates insufficient funds. AC01 indicates invalid account format. "
                "RR04 indicates regulatory/compliance reason and must ALWAYS escalate without repair."
            ),
        ),
        RunbookSection(
            section_id="OPS-PAY-08",
            title="Beneficiary mismatches and invalid accounts",
            category=Category.PAYMENT,
            applicable_codes=("PAY_WRONG_BENEFICIARY", "PAY_INVALID_ACCOUNT", "PAY_MISSING_FIELD"),
            text=(
                "Invalid IBAN mod-97 checksums or malformed BICs require RESUBMIT_CORRECTED_PAYMENT only when "
                "verified evidence supplies the replacement. Missing mandatory fields (purpose, charge bearer, creditor name) "
                "also require evidence-backed correction. Never invent an IBAN or account number."
            ),
        ),
        RunbookSection(
            section_id="OPS-PAY-09",
            title="Amount and charge-bearer discrepancies",
            category=Category.PAYMENT,
            applicable_codes=("PAY_AMOUNT_MISMATCH", "PAY_CHARGE_BEARER_MISMATCH"),
            text=(
                "Never auto-adjust payment amounts. For charge-bearer mismatches compare canonical ISO 20022 codes "
                "(OUR=DEBT, SHA=SHAR, BEN=CRED) and propose RESUBMIT_CORRECTED_PAYMENT citing instruction and message."
            ),
        ),
        RunbookSection(
            section_id="OPS-PAY-10",
            title="Duplicate payment detection and near-duplicates",
            category=Category.PAYMENT,
            applicable_codes=("PAY_DUPLICATE",),
            text=(
                "Exact duplicate UETRs use CLOSE_DUPLICATE or GENERATE_CANCEL_REQUEST (camt.056) if already dispatched. "
                "Near-duplicates (same UETR, different amount) must NOT be silently deduplicated: escalate immediately."
            ),
        ),
        RunbookSection(
            section_id="OPS-PAY-11",
            title="Cut-off windows, holidays, and sanctions holds",
            category=Category.PAYMENT,
            applicable_codes=("PAY_CUTOFF_MISSED", "PAY_SANCTIONS_HOLD"),
            text=(
                "Scheme cut-offs are timezone- and holiday-aware; timestamps equal to cut-off are accepted (inclusive rule). "
                "Missed cut-offs propose USE_NEXT_CUTOFF. Any PAY_SANCTIONS_HOLD MUST skip repair and escalate to compliance."
            ),
        ),
    ]
