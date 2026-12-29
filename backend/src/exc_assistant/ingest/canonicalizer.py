"""Canonicalizer converting raw XML/MT attachments into validated PaymentMessages."""

import hashlib
from pathlib import Path

from exc_assistant.ingest.iso20022_parser import parse_iso20022_message
from exc_assistant.ingest.iso20022_validation import Iso20022ValidationError
from exc_assistant.ingest.mt_parser import parse_mt_message, validate_mt_message
from exc_assistant.ingest.xsd_validator import XsdValidator
from exc_assistant.models.labels import RawAttachment
from exc_assistant.models.payment import PaymentMessage


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonicalize_attachments(
    attachments: tuple[RawAttachment, ...],
    xsd_validator: XsdValidator | None = None,
) -> tuple[list[PaymentMessage], list[str]]:
    """Validate and parse every attachment; collect any structural/parse errors."""
    validator = xsd_validator or XsdValidator(Path("data/xsd"))
    messages: list[PaymentMessage] = []
    errors: list[str] = []

    for att in attachments:
        if att.format == "xml":
            res = validator.validate(att.content, att.msg_type)
            if not res.valid:
                errors.append(f"{att.filename}: XSD validation failed: {'; '.join(res.errors)}")
                continue
            try:
                messages.append(
                    parse_iso20022_message(att.content, att.msg_type, source_id=att.filename)
                )
            except Iso20022ValidationError as exc:
                errors.append(f"{att.filename}: ISO 20022 validation failed: {exc}")
        elif att.format == "mt":
            mt_errs = validate_mt_message(att.content, att.msg_type)
            if mt_errs:
                errors.append(f"{att.filename}: MT validation failed: {'; '.join(mt_errs)}")
                continue
            messages.append(parse_mt_message(att.content, att.msg_type, source_id=att.filename))
        else:
            errors.append(f"{att.filename}: unsupported attachment format '{att.format}'")

    return messages, errors
