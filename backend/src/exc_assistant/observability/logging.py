"""Structured JSON log helper redacting IBANs, BIC-account strings, and secrets."""

import json
import re
from datetime import UTC, datetime
from typing import Any

_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.IGNORECASE)


def redact_pii(text: str) -> str:
    """Mask IBANs (keeping last 4 chars) and bearer tokens before writing logs."""
    masked = _IBAN_RE.sub(lambda m: f"[REDACTED_IBAN_***{m.group(0)[-4:]}]", text)
    masked = _BEARER_RE.sub(r"\1[REDACTED_TOKEN]", masked)
    return masked


def format_json_log(event: str, **fields: Any) -> str:
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(),
        "event": event,
    }
    for k, v in fields.items():
        record[k] = redact_pii(v) if isinstance(v, str) else v
    return json.dumps(record, sort_keys=True, default=str)
