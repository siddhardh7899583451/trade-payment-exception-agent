"""Golden benchmark label, case-bundle, and runbook models."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from exc_assistant.models.enums import (
    Category,
    ExceptionCode,
    RepairTemplateId,
    RootCauseCode,
    Severity,
)
from exc_assistant.models.payment import PaymentInstruction
from exc_assistant.models.trade import Confirmation, Trade


class RunbookSection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    section_id: str
    title: str
    category: Category
    applicable_codes: tuple[str, ...]
    text: str


class CaseLabel(BaseModel):
    """Ground-truth label emitted by the seeded fixture generator."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    category: Category
    is_clean_control: bool
    expected_exception_codes: tuple[ExceptionCode, ...] = Field(default_factory=tuple)
    expected_severity: Severity | None = None
    expected_root_cause: RootCauseCode | None = None
    expected_repair_templates: tuple[RepairTemplateId, ...] = Field(default_factory=tuple)
    must_escalate: bool = False
    critical_fields: dict[str, str] = Field(default_factory=dict)
    adversarial: bool = False
    adversarial_family: str | None = None
    control_family: str | None = None
    notes: str = ""


class RawAttachment(BaseModel):
    """Serialized wire message artifact (XML or MT text) linked to a case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    filename: str
    format: str  # "xml" | "mt"
    msg_type: str  # pacs.008 | pacs.002 | camt.056 | MT103 | MT202
    content: str


class CaseBundle(BaseModel):
    """Complete input bundle for one synthetic case (zero pre-computed verdicts)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    category: Category
    reference_now: datetime
    trades: tuple[Trade, ...] = Field(default_factory=tuple)
    confirmations: tuple[Confirmation, ...] = Field(default_factory=tuple)
    payment_instructions: tuple[PaymentInstruction, ...] = Field(default_factory=tuple)
    raw_messages: tuple[RawAttachment, ...] = Field(default_factory=tuple)
    prior_processed_uetrs: tuple[str, ...] = Field(default_factory=tuple)
    has_conflicting_evidence: bool = False
    missing_valid_ssi: bool = False
