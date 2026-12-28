"""Allowlist mapping root-cause codes to permitted repair templates and escalation policy."""

from exc_assistant.models.enums import ExceptionCode, RepairTemplateId, RootCauseCode

ALWAYS_ESCALATE_EXCEPTIONS: frozenset[ExceptionCode] = frozenset(
    {
        ExceptionCode.PAY_SANCTIONS_HOLD,
        ExceptionCode.NEEDS_MANUAL,
    }
)

ALWAYS_ESCALATE_ROOT_CAUSES: frozenset[RootCauseCode] = frozenset(
    {
        RootCauseCode.REGULATORY_OR_SCREENING_HOLD,
        RootCauseCode.UNKNOWN_NEEDS_REVIEW,
    }
)

ALLOWED_REPAIRS_BY_ROOT_CAUSE: dict[RootCauseCode, frozenset[RepairTemplateId]] = {
    RootCauseCode.BENEFICIARY_ACCOUNT_CLOSED: frozenset({RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION}),
    RootCauseCode.INSUFFICIENT_FUNDS: frozenset({RepairTemplateId.USE_NEXT_CUTOFF}),
    RootCauseCode.INVALID_ACCOUNT_FORMAT: frozenset({RepairTemplateId.RESUBMIT_CORRECTED_PAYMENT}),
    RootCauseCode.CORRECTED_SSI_AVAILABLE: frozenset({RepairTemplateId.AMEND_BENEFICIARY_INSTRUCTION}),
    RootCauseCode.CONFIRMATION_KEYING_ERROR: frozenset(
        {
            RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT,
            RepairTemplateId.RESUBMIT_CORRECTED_PAYMENT,
        }
    ),
    RootCauseCode.TRADE_AMENDMENT_NOT_REFLECTED: frozenset({RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT}),
    RootCauseCode.STALE_SSI: frozenset({RepairTemplateId.REQUEST_CONFIRMATION_AMENDMENT}),
    RootCauseCode.MISSING_COUNTERPARTY_CONFIRMATION: frozenset({RepairTemplateId.REQUEST_CONFIRMATION_CHASE}),
    RootCauseCode.DUPLICATE_SUBMISSION: frozenset(
        {
            RepairTemplateId.CLOSE_DUPLICATE,
            RepairTemplateId.GENERATE_CANCEL_REQUEST,
        }
    ),
    RootCauseCode.CUTOFF_WINDOW_MISSED: frozenset({RepairTemplateId.USE_NEXT_CUTOFF}),
    RootCauseCode.CHARGE_BEARER_MISMATCH: frozenset({RepairTemplateId.RESUBMIT_CORRECTED_PAYMENT}),
    RootCauseCode.MANDATORY_FIELD_OMITTED: frozenset({RepairTemplateId.RESUBMIT_CORRECTED_PAYMENT}),
    RootCauseCode.REGULATORY_OR_SCREENING_HOLD: frozenset(),
    RootCauseCode.UNKNOWN_NEEDS_REVIEW: frozenset(),
}


def is_template_allowed(root_cause: RootCauseCode, template_id: RepairTemplateId) -> bool:
    return template_id in ALLOWED_REPAIRS_BY_ROOT_CAUSE.get(root_cause, frozenset())
