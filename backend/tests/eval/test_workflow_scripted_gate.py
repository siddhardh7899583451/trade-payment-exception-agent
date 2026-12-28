"""Hard-gate scripted workflow evaluation test (Milestone M2)."""

from pathlib import Path

from exc_assistant.eval.workflow_eval import evaluate_workflow_scripted
from exc_assistant.fixtures.generator import generate_dataset


def test_workflow_scripted_passes_all_gates(tmp_path: Path) -> None:
    d = tmp_path / "gen"
    generate_dataset(seed=42, out_dir=d)
    report = evaluate_workflow_scripted(data_dir=d, xsd_dir=Path("data/xsd"))
    assert report.all_gates_passed, f"Workflow gate failures: {report.failures}"
    assert len(report.failures) == 0
