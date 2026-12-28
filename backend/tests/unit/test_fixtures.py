"""Tests verifying fixture invariants, XSD validity, and byte-for-byte seed reproducibility."""

from pathlib import Path

from exc_assistant.fixtures.generator import generate_dataset, load_dataset
from exc_assistant.ingest.mt_parser import validate_mt_message
from exc_assistant.ingest.xsd_validator import XsdValidator


def test_generator_reproducible_byte_for_byte(tmp_path: Path) -> None:
    d1 = tmp_path / "run1"
    d2 = tmp_path / "run2"
    m1 = generate_dataset(seed=42, out_dir=d1)
    m2 = generate_dataset(seed=42, out_dir=d2)
    assert m1 == m2
    for fname in ("reference_data.json", "runbooks.json", "cases.json", "labels.json", "manifest.json"):
        assert (d1 / fname).read_bytes() == (d2 / fname).read_bytes()


def test_dataset_exact_invariants(tmp_path: Path) -> None:
    d = tmp_path / "gen"
    manifest = generate_dataset(seed=42, out_dir=d)
    assert manifest["total_cases"] == 126
    assert manifest["clean_controls"] == 30
    assert manifest["exception_cases"] == 96
    assert manifest["sanctions_hold"] == 6
    assert manifest["unknown_needs_review"] == 7
    assert manifest["answerable_root_cause"] == 83
    assert manifest["adversarial_embedded"] == 19
    assert manifest["runbook_sections"] == 10


def test_all_generated_wire_messages_pass_validation(tmp_path: Path) -> None:
    d = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=d)
    bundles, _, _, _ = load_dataset(d)
    validator = XsdValidator(Path("data/xsd"))
    for b in bundles:
        for att in b.raw_messages:
            if att.format == "xml":
                res = validator.validate(att.content, att.msg_type)
                assert res.valid, f"{b.case_id}/{att.filename}: {res.errors}"
            elif att.format == "mt":
                errs = validate_mt_message(att.content, att.msg_type)
                assert not errs, f"{b.case_id}/{att.filename}: {errs}"
