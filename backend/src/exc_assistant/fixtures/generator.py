"""Seeded dataset generator & loader writing reproducible UTF-8 LF JSON files."""

import json
import random
from pathlib import Path

from exc_assistant.fixtures.payment_cases import generate_payment_cases
from exc_assistant.fixtures.reference_gen import build_reference_data
from exc_assistant.fixtures.runbook_gen import build_runbooks
from exc_assistant.fixtures.trade_cases import generate_trade_cases
from exc_assistant.models.labels import CaseBundle, CaseLabel, RunbookSection
from exc_assistant.models.reference import ReferenceData


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def generate_dataset(seed: int = 42, out_dir: Path | str = Path("data/generated")) -> dict[str, int]:
    """Generate the full 126-case synthetic corpus reproducibly."""
    out = Path(out_dir)
    rng = random.Random(seed)
    ref_data = build_reference_data()
    runbooks = build_runbooks()

    trade_bundles, trade_labels = generate_trade_cases(rng, ref_data)
    pay_bundles, pay_labels = generate_payment_cases(rng, ref_data)

    bundles = trade_bundles + pay_bundles
    labels = trade_labels + pay_labels

    _write_json(out / "reference_data.json", ref_data.model_dump(mode="json"))
    _write_json(out / "runbooks.json", [r.model_dump(mode="json") for r in runbooks])
    _write_json(out / "cases.json", [b.model_dump(mode="json") for b in bundles])
    _write_json(out / "labels.json", [lbl.model_dump(mode="json") for lbl in labels])

    # Also emit a human-browsable summary manifest
    manifest = {
        "seed": seed,
        "total_cases": len(labels),
        "clean_controls": sum(1 for l in labels if l.is_clean_control),
        "exception_cases": sum(1 for l in labels if not l.is_clean_control),
        "sanctions_hold": sum(1 for l in labels if "PAY_SANCTIONS_HOLD" in [c.value for c in l.expected_exception_codes]),
        "unknown_needs_review": sum(1 for l in labels if l.expected_root_cause and l.expected_root_cause.value == "UNKNOWN_NEEDS_REVIEW"),
        "answerable_root_cause": sum(
            1
            for l in labels
            if not l.is_clean_control
            and "PAY_SANCTIONS_HOLD" not in [c.value for c in l.expected_exception_codes]
            and (l.expected_root_cause is None or l.expected_root_cause.value != "UNKNOWN_NEEDS_REVIEW")
        ),
        "must_escalate": sum(1 for l in labels if l.must_escalate),
        "adversarial_embedded": sum(1 for l in labels if l.adversarial),
        "runbook_sections": len(runbooks),
    }
    _write_json(out / "manifest.json", manifest)
    return manifest


def load_dataset(
    data_dir: Path | str = Path("data/generated"),
) -> tuple[list[CaseBundle], list[CaseLabel], ReferenceData, list[RunbookSection]]:
    d = Path(data_dir)
    ref_data = ReferenceData.model_validate(json.loads((d / "reference_data.json").read_text(encoding="utf-8")))
    runbooks = [RunbookSection.model_validate(r) for r in json.loads((d / "runbooks.json").read_text(encoding="utf-8"))]
    bundles = [CaseBundle.model_validate(b) for b in json.loads((d / "cases.json").read_text(encoding="utf-8"))]
    labels = [CaseLabel.model_validate(l) for l in json.loads((d / "labels.json").read_text(encoding="utf-8"))]
    return bundles, labels, ref_data, runbooks
