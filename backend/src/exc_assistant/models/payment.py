"""Canonical payment instruction & wire message models."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from exc_assistant.models.enums import ChargeBearer, MessageType, PaymentStatus, ScreeningStatus


class PaymentInstruction(BaseModel):
    """Expected payment instruction from the bank's booking system."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    instruction_id: str
    uetr: str
    end_to_end_id: str
    amount: Decimal
    currency: str
    debtor_name: str
    creditor_name: str
    creditor_iban: str
    creditor_bic: str
    charge_bearer: ChargeBearer
    counterparty_id: str
    value_date: date
    created_at: datetime
    purpose_code: str = "TRAD"
    screening_status: ScreeningStatus = ScreeningStatus.CLEAR
    internal_note: str | None = None


class PaymentMessage(BaseModel):
    """Canonicalized representation of pacs.008, pacs.002, camt.056, MT103, MT202."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    msg_id: str
    msg_type: MessageType
    uetr: str
    end_to_end_id: str
    amount: Decimal | None = None
    currency: str | None = None
    debtor_name: str | None = None
    creditor_name: str | None = None
    creditor_iban: str | None = None
    creditor_bic: str | None = None
    charge_bearer: ChargeBearer | None = None
    purpose_code: str | None = None
    remittance_info: str | None = None
    value_date: date | None = None
    created_at: datetime | None = None
    status: PaymentStatus = PaymentStatus.NONE
    reject_reason: str | None = None
    additional_info: str | None = None
    original_msg_id: str | None = None
    source_id: str = ""
    raw_sha256: str = ""
