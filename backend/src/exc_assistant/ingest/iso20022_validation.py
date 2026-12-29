"""Strict deterministic ISO 20022 validation helpers (no network, no LLM).

Covers namespace checks, ISO 4217 currency codes, and exact-Decimal amount
precision rules (negative, zero, non-finite, non-numeric, and excess-precision
amounts are rejected).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from lxml import etree

# ISO 4217 currency -> allowed fractional digits (minor units).
CURRENCY_MINOR_UNITS: dict[str, int] = {
    "EUR": 2,
    "USD": 2,
    "GBP": 2,
    "CHF": 2,
    "JPY": 0,
    "SEK": 2,
    "NOK": 2,
    "DKK": 2,
    "CAD": 2,
    "AUD": 2,
    "NZD": 2,
    "CNY": 2,
    "HKD": 2,
    "SGD": 2,
    "INR": 2,
    "ZAR": 2,
    "MXN": 2,
    "BRL": 2,
    "PLN": 2,
    "CZK": 2,
    "HUF": 2,
    "RON": 2,
    "TRY": 2,
    "AED": 2,
    "SAR": 2,
    "KRW": 0,
    "ILS": 2,
}

MAX_AMOUNT_DIGITS = 18
_DECIMAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")


class Iso20022ValidationError(ValueError):
    """Raised when an ISO 20022 message violates namespace, currency, or amount rules."""


def validate_namespace(root: etree._Element, expected_namespace: str) -> None:
    """Reject any root element whose namespace is not the expected message namespace."""
    if not isinstance(root.tag, str):
        raise Iso20022ValidationError("Invalid ISO 20022 document root")
    qname = etree.QName(root)
    if qname.namespace != expected_namespace:
        raise Iso20022ValidationError(
            f"Namespace mismatch: expected {expected_namespace}, got {qname.namespace or 'no namespace'}"
        )
    if qname.localname != "Document":
        raise Iso20022ValidationError(
            f"Unexpected root element '{qname.localname}' (expected 'Document')"
        )


def parse_strict_amount(text: str | None, currency: str | None) -> tuple[Decimal, str]:
    """Parse a positive finite Decimal amount with currency-specific precision checks."""
    if currency is None or not currency.strip():
        raise Iso20022ValidationError("Missing currency attribute on amount element")
    code = currency.strip()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise Iso20022ValidationError(f"Invalid ISO 4217 currency code: {currency!r}")
    minor_units = CURRENCY_MINOR_UNITS.get(code)
    if minor_units is None:
        raise Iso20022ValidationError(f"Unsupported ISO 4217 currency code: {code}")

    if text is None or not text.strip():
        raise Iso20022ValidationError("Missing amount value")
    raw = text.strip()
    if not _DECIMAL_RE.fullmatch(raw):
        raise Iso20022ValidationError(f"Invalid decimal amount syntax for {code}: {raw!r}")
    try:
        amount = Decimal(raw)
    except InvalidOperation as exc:
        raise Iso20022ValidationError(f"Invalid decimal amount for {code}: {raw!r}") from exc
    if not amount.is_finite():
        raise Iso20022ValidationError(f"Non-finite amount rejected for {code}: {raw!r}")
    if amount <= 0:
        raise Iso20022ValidationError(f"Non-positive amount rejected for {code}: {raw!r}")
    exponent = amount.as_tuple().exponent
    assert isinstance(exponent, int)
    if exponent < -minor_units:
        raise Iso20022ValidationError(
            f"Excess decimal precision for {code}: {raw!r} exceeds {minor_units} minor unit(s)"
        )
    if len(amount.as_tuple().digits) > MAX_AMOUNT_DIGITS:
        raise Iso20022ValidationError(
            f"Amount exceeds {MAX_AMOUNT_DIGITS}-digit ISO 20022 limit: {raw!r}"
        )
    return amount, code
