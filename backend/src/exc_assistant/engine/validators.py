"""Pure deterministic format & normalization validators (no LLM, no I/O)."""

import re
import unicodedata
from decimal import Decimal

IBAN_LENGTHS: dict[str, int] = {
    "DE": 22,
    "GB": 22,
    "FR": 27,
    "NL": 18,
    "ES": 24,
    "IT": 27,
    "BE": 16,
    "CH": 21,
    "AT": 20,
    "LU": 20,
    "IE": 22,
}

_BIC_RE = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")
_ISO_4217 = frozenset({"EUR", "USD", "GBP", "CHF", "JPY", "SEK", "NOK", "DKK", "CAD"})
_LEI_RE = re.compile(r"^[A-Z0-9]{18}\d{2}$")
_UETR_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def normalize_name(name: str, *, strip_diacritics: bool = True) -> str:
    """Normalize legal/beneficiary names for deterministic comparison."""
    text = unicodedata.normalize("NFKD" if strip_diacritics else "NFKC", name)
    if strip_diacritics:
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^A-Za-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip().upper()


def compute_iban_check_digits(country_code: str, bban: str) -> str:
    """Compute ISO 13616 mod-97 check digits for a country code + BBAN."""
    rearranged = f"{bban}{country_code.upper()}00"
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
    remainder = int(numeric) % 97
    return f"{98 - remainder:02d}"


def build_valid_iban(country_code: str, bban: str) -> str:
    """Construct a checksum-valid synthetic IBAN."""
    cc = country_code.upper()
    clean_bban = bban.replace(" ", "").upper()
    cd = compute_iban_check_digits(cc, clean_bban)
    return f"{cc}{cd}{clean_bban}"


def is_valid_iban(iban: str | None) -> bool:
    """Validate IBAN country length, characters, and ISO 13616 mod-97 checksum."""
    if not iban:
        return False
    clean = iban.replace(" ", "").upper()
    if len(clean) < 15 or len(clean) > 34 or not clean.isalnum():
        return False
    country = clean[:2]
    if not country.isalpha() or not clean[2:4].isdigit():
        return False
    expected_len = IBAN_LENGTHS.get(country)
    if expected_len is not None and len(clean) != expected_len:
        return False
    rearranged = clean[4:] + clean[:4]
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
    return int(numeric) % 97 == 1


def is_valid_bic(bic: str | None) -> bool:
    """Validate 8- or 11-character ISO 9362 BIC structure."""
    if not bic:
        return False
    return bool(_BIC_RE.match(bic.strip().upper()))


def is_valid_currency(ccy: str | None) -> bool:
    if not ccy:
        return False
    return ccy.strip().upper() in _ISO_4217


def is_valid_lei(lei: str | None) -> bool:
    if not lei:
        return False
    return bool(_LEI_RE.match(lei.strip().upper()))


def is_valid_uetr(uetr: str | None) -> bool:
    """Validate UUIDv4-style Unique End-to-end Transaction Reference (UETR) format."""
    if not uetr:
        return False
    return bool(_UETR_RE.fullmatch(uetr.strip()))


def price_diff_bps(expected: Decimal, actual: Decimal) -> Decimal:
    """Return absolute basis-point difference between two exact Decimal prices."""
    if expected == Decimal("0"):
        return Decimal("0") if actual == Decimal("0") else Decimal("999999")
    return (abs(actual - expected) / abs(expected)) * Decimal("10000")
