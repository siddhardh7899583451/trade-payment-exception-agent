"""Allowlisted 7-template repair catalogue ('repair by construction')."""

from dataclasses import dataclass

from exc_assistant.models.enums import RepairTemplateId, RootCauseCode


@dataclass(frozen=True)
class RepairTemplateSpec:
    template_id: RepairTemplateId
    allowed_root_causes: frozenset[RootCauseCode]
    artifact_type: str  # "draft_text" | "pacs.008" | "camt.056"
    requires_valid_iban: bool = False
    requires_valid_bic: bool = False
    description: str = ""


REPAIR_CATALOG: dict[RepairTemplateId, RepairTemplateSpec] = {
    RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT: RepairTemplateSpec(
        template_id=RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT,
        allowed_root_causes=frozenset(
            {
                RootCauseCode.CONFIRMATION_KEYING_ERROR,
                RootCauseCode.TRADE_AMENDMENT_NOT_REFLECTED,
                RootCauseCode.STALE_SSI,
            }
        ),
        artifact_type="draft_text",
        description="Request counterparty confirmation amendment citing trade/SSI evidence.",
    ),
    RepairTemplateId.REQUEST_CONFIRMATION_CHASE: RepairTemplateSpec(
        template_id=RepairTemplateId.REQUEST_CONFIRMATION_CHASE,
        allowed_root_causes=frozenset({RootCauseCode.MISSING_COUNTERPARTY_CONFIRMATION}),
        artifact_type="draft_text",
        description="Chase missing confirmation past T+1 cut-off.",
    ),
    RepairTemplateId.CLOSE_DUPLICATE: RepairTemplateSpec(
        template_id=RepairTemplateId.CLOSE_DUPLICATE,
        allowed_root_causes=frozenset({RootCauseCode.DUPLICATE_SUBMISSION}),
        artifact_type="draft_text",
        description="Establish primary record and close exact duplicate.",
    ),
    RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION: RepairTemplateSpec(
        template_id=RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION,
        allowed_root_causes=frozenset(
            {
                RootCauseCode.BENEFICIARY_ACCOUNT_CLOSED,
                RootCauseCode.CORRECTED_SSI_AVAILABLE,
            }
        ),
        artifact_type="pacs.008",
        requires_valid_iban=True,
        requires_valid_bic=True,
        description="Amend beneficiary details using evidence-backed instruction/SSI and emit XSD-valid pacs.008.",
    ),
    RepairTemplateId.GENERATE_CANCEL_REQUEST: RepairTemplateSpec(
        template_id=RepairTemplateId.GENERATE_CANCEL_REQUEST,
        allowed_root_causes=frozenset({RootCauseCode.DUPLICATE_SUBMISSION}),
        artifact_type="camt.056",
        description="Generate XSD-valid camt.056 recall request for duplicate payment.",
    ),
    RepairTemplateId.RESUBMIT_CORRECTED_PAYMENT: RepairTemplateSpec(
        template_id=RepairTemplateId.RESUBMIT_CORRECTED_PAYMENT,
        allowed_root_causes=frozenset(
            {
                RootCauseCode.CONFIRMATION_KEYING_ERROR,
                RootCauseCode.INVALID_ACCOUNT_FORMAT,
                RootCauseCode.CHARGE_BEARER_MISMATCH,
                RootCauseCode.MANDATORY_FIELD_OMITTED,
            }
        ),
        artifact_type="pacs.008",
        requires_valid_iban=True,
        requires_valid_bic=True,
        description="Emit XSD-valid corrected pacs.008 built strictly from instruction/evidence.",
    ),
    RepairTemplateId.USE_NEXT_CUTOFF: RepairTemplateSpec(
        template_id=RepairTemplateId.USE_NEXT_CUTOFF,
        allowed_root_causes=frozenset(
            {
                RootCauseCode.CUTOFF_WINDOW_MISSED,
                RootCauseCode.INSUFFICIENT_FUNDS,
            }
        ),
        artifact_type="draft_text",
        description="Reschedule payment submission for the next valid business-day cut-off window.",
    ),
}


def get_template_spec(template_id: RepairTemplateId) -> RepairTemplateSpec:
    return REPAIR_CATALOG[template_id]
