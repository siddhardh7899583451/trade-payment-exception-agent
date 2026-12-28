"""Tests for IBAN mod-97, BIC, name normalization, XSD subset, and XXE rejection."""

from decimal import Decimal
from pathlib import Path

from exc_assistant.engine.validators import (
    build_valid_iban,
    is_valid_bic,
    is_valid_iban,
    normalize_name,
    price_diff_bps,
)
from exc_assistant.ingest.xsd_validator import XsdValidator


def test_iban_mod97_and_country_length() -> None:
    valid_de = build_valid_iban("DE", "370400440532013000")
    assert is_valid_iban(valid_de)
    assert is_valid_iban(f"{valid_de[:4]} {valid_de[4:]}")
    assert not is_valid_iban("DE00370400440532013000")
    assert not is_valid_iban("DE89370400440532013")  # wrong length


def test_bic_and_name_normalization() -> None:
    assert is_valid_bic("ALPHDEFFXXX")
    assert is_valid_bic("ALPHDEFF")
    assert not is_valid_bic("BADBIC")
    assert normalize_name("  Société  Générale Alpha ") == normalize_name("Societe Generale Alpha")


def test_price_diff_bps_exact_decimal() -> None:
    assert price_diff_bps(Decimal("1000.00"), Decimal("1000.04")) == Decimal("0.4000")


def test_xxe_and_malformed_xml_rejected() -> None:
    validator = XsdValidator(Path("data/xsd"))
    xxe = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08"><x>&xxe;</x></Document>'
    )
    res = validator.validate(xxe, "pacs.008")
    assert not res.valid
    assert any("XXE" in e or "DOCTYPE" in e for e in res.errors)

    bad_ns = '<Document xmlns="urn:wrong:ns"></Document>'
    res2 = validator.validate(bad_ns, "pacs.008")
    assert not res2.valid
    assert any("Namespace mismatch" in e for e in res2.errors)
