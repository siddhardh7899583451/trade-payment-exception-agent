"""Subset parser & field-rule validator for simplified SWIFT MT103 / MT202 fixtures."""

import hashlib
import re
from datetime import UTC, date, datetime
from decimal import Decimal

from exc_assistant.models.enums import ChargeBearer, MessageType
from exc_assistant.models.payment import PaymentMessage

_FIELD_RE = re.compile(r"^:(\d{2,3}[A-Z]?):(.*)$")
_TAG_32A_RE = re.compile(r"^(\d{6})([A-Z]{3})(\d+(?:,\d{1,2})?)$")

MT_TO_ISO_CHARGE_BEARER: dict[str, ChargeBearer] = {
    "OUR": ChargeBearer.DEBT,
    "SHA": ChargeBearer.SHAR,
    "BEN": ChargeBearer.CRED,
}


def _extract_tags(raw_mt: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    current_tag: str | None = None
    for line in raw_mt.splitlines():
        if line.strip() in {"", "-}", "}"}:
            continue
        match = _FIELD_RE.match(line.strip())
        if match:
            current_tag = match.group(1)
            tags[current_tag] = match.group(2).strip()
        elif current_tag is not None:
            tags[current_tag] = f"{tags[current_tag]}\n{line.strip()}"
    return tags


def validate_mt_message(raw_mt: str, msg_type: str) -> list[str]:
    """Validate required fields and basic lengths for MT103/MT202 subset."""
    errors: list[str] = []
    tags = _extract_tags(raw_mt)
    required = ["20", "32A", "59"] if msg_type == MessageType.MT103.value else ["20", "32A", "58A"]
    for tag in required:
        if tag not in tags:
            errors.append(f"Missing required MT tag :{tag}:")
    if "32A" in tags and not _TAG_32A_RE.match(tags["32A"]):
        errors.append(f"Invalid :32A: format: {tags['32A']}")
    if "71A" in tags and tags["71A"] not in MT_TO_ISO_CHARGE_BEARER:
        errors.append(f"Invalid :71A: charge bearer: {tags['71A']}")
    if "20" in tags and len(tags["20"]) > 16:
        errors.append("Tag :20: exceeds 16-character SWIFT limit")
    return errors


def parse_mt_message(raw_mt: str, msg_type: str, source_id: str = "") -> PaymentMessage:
    """Parse a simplified MT103 or MT202 text fixture into PaymentMessage."""
    tags = _extract_tags(raw_mt)
    raw_sha = hashlib.sha256(raw_mt.encode("utf-8")).hexdigest()

    value_date: date | None = None
    currency: str | None = None
    amount: Decimal | None = None
    if "32A" in tags:
        m = _TAG_32A_RE.match(tags["32A"])
        if m:
            yymmdd, currency, amt_raw = m.groups()
            value_date = date(2000 + int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6]))
            amount = Decimal(amt_raw.replace(",", "."))

    creditor_iban: str | None = None
    creditor_name: str | None = None
    if "59" in tags:
        lines = tags["59"].splitlines()
        if lines and lines[0].startswith("/"):
            creditor_iban = lines[0][1:].strip() or None
            creditor_name = " ".join(lines[1:]).strip() or None
        else:
            creditor_name = " ".join(lines).strip() or None

    debtor_name = tags.get("50K") or tags.get("52A")
    creditor_bic = tags.get("57A") or tags.get("58A")
    charge_raw = tags.get("71A")
    charge_bearer = MT_TO_ISO_CHARGE_BEARER.get(charge_raw) if charge_raw else None
    created_at = None
    if "13C" in tags:
        created_at = datetime.fromisoformat(tags["13C"]).astimezone(UTC)

    return PaymentMessage(
        msg_id=tags.get("20", ""),
        msg_type=MessageType(msg_type),
        uetr=tags.get("121", ""),
        end_to_end_id=tags.get("21", tags.get("20", "")),
        amount=amount,
        currency=currency,
        debtor_name=debtor_name.replace("\n", " ") if debtor_name else None,
        creditor_name=creditor_name,
        creditor_iban=creditor_iban,
        creditor_bic=creditor_bic,
        charge_bearer=charge_bearer,
        purpose_code=tags.get("26T"),
        remittance_info=tags.get("70"),
        value_date=value_date,
        created_at=created_at,
        source_id=source_id,
        raw_sha256=raw_sha,
    )
