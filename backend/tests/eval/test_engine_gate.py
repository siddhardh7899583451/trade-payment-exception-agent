"""Hard-gate evaluation test for Milestone M1 deterministic reconciliation engine."""

from pathlib import Path

from exc_assistant.eval.engine_eval import evaluate_engine
from exc_assistant.fixtures.generator import generate_dataset


def test_engine_eval_passes_all_hard_gates(tmp_path: Path) -> None:
    d = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=d)
    report = evaluate_engine(data_dir=d, xsd_dir=Path("data/xsd"))
    assert report.all_gates_passed, f"Gate failures: {report.failures}"
    assert len(report.failures) == 0
