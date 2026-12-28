"""Deterministic ISO 20022 XML artifact generators (camt.056 & corrected pacs.008)."""

from datetime import UTC, datetime

from exc_assistant.fixtures.xml_templates import build_camt056_xml, build_pacs008_xml
from exc_assistant.models.payment import PaymentInstruction


def generate_corrected_pacs008(
    instruction: PaymentInstruction,
    *,
    msg_id_suffix: str = "RPR",
    created_at: datetime | None = None,
    remittance_info: str = "Corrected payment resubmission (synthetic)",
) -> str:
    """Build a corrected pacs.008 strictly from the verified PaymentInstruction."""
    ts = (created_at or instruction.created_at).astimezone(UTC)
    return build_pacs008_xml(
        msg_id=f"PACS008-{instruction.instruction_id}-{msg_id_suffix}",
        created_at_iso=ts.isoformat(),
        end_to_end_id=instruction.end_to_end_id,
        uetr=instruction.uetr,
        amount=instruction.amount,
        currency=instruction.currency,
        value_date_iso=instruction.value_date.isoformat(),
        debtor_name=instruction.debtor_name,
        creditor_name=instruction.creditor_name,
        creditor_iban=instruction.creditor_iban,
        creditor_bic=instruction.creditor_bic,
        charge_bearer=instruction.charge_bearer.value,
        purpose_code=instruction.purpose_code,
        remittance_info=remittance_info,
    )


def generate_camt056_cancel(
    instruction: PaymentInstruction,
    *,
    orgnl_msg_id: str,
    reason_code: str = "DUPL",
    created_at: datetime | None = None,
) -> str:
    """Build a camt.056 cancellation request strictly from verified instruction refs."""
    ts = (created_at or instruction.created_at).astimezone(UTC)
    return build_camt056_xml(
        assignment_id=f"ASGN-{instruction.instruction_id}",
        created_at_iso=ts.isoformat(),
        cancel_id=f"CXL-{instruction.instruction_id}",
        orgnl_msg_id=orgnl_msg_id,
        orgnl_end_to_end_id=instruction.end_to_end_id,
        orgnl_uetr=instruction.uetr,
        amount=instruction.amount,
        currency=instruction.currency,
        reason_code=reason_code,
        additional_info="Synthetic duplicate payment recall request",
    )
