"""Engine-layer evaluation runner (deterministic, zero LLM)."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path

from exc_assistant.config.priority import DEFAULT_PRIORITY_CONFIG
from exc_assistant.config.tolerances import DEFAULT_TOLERANCE_CONFIG
from exc_assistant.engine.reconciler import ReconciliationEngine
from exc_assistant.eval.gates import build_engine_gates
from exc_assistant.eval.metrics import compute_per_code_stats
from exc_assistant.fixtures.generator import load_dataset
from exc_assistant.models.audit import EvalReport


def _git_commit_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "uncommitted"
    except Exception:
        return "uncommitted"


def evaluate_engine(
    data_dir: Path | str = Path("data/generated"),
    xsd_dir: Path | str = Path("data/xsd"),
) -> EvalReport:
    bundles, labels, ref_data, _ = load_dataset(data_dir)
    engine = ReconciliationEngine(xsd_dir=xsd_dir)
    summary = engine.reconcile_batch(bundles, ref_data)
    results_by_id = {r.case_id: r for r in summary.results}

    clean_labels = [l for l in labels if l.is_clean_control]
    exc_labels = [l for l in labels if not l.is_clean_control]

    false_flags = 0
    clean_llm_calls = 0
    failures: list[str] = []

    for lbl in clean_labels:
        res = results_by_id[lbl.case_id]
        if not res.matched:
            false_flags += 1
            failures.append(
                f"FALSE_FLAG {lbl.case_id} ({lbl.control_family}): {[c.value for c in res.exception_codes]}"
            )
        if res.llm_required:
            clean_llm_calls += 1

    detected = 0
    exact_code_matches = 0
    severity_matches = 0

    for lbl in exc_labels:
        res = results_by_id[lbl.case_id]
        if not res.matched:
            detected += 1
        expected_set = set(lbl.expected_exception_codes)
        predicted_set = set(res.exception_codes)
        if expected_set == predicted_set:
            exact_code_matches += 1
        else:
            failures.append(
                f"CODE_MISMATCH {lbl.case_id}: expected={sorted(c.value for c in expected_set)} got={sorted(c.value for c in predicted_set)}"
            )
        max_sev = res.exceptions[0].severity if res.exceptions else None
        if max_sev == lbl.expected_severity:
            severity_matches += 1
        else:
            failures.append(
                f"SEVERITY_MISMATCH {lbl.case_id}: expected={lbl.expected_severity} got={max_sev}"
            )

    metrics = build_engine_gates(
        detected=detected,
        total_exceptions=len(exc_labels),
        false_flags=false_flags,
        total_clean=len(clean_labels),
        exact_code_matches=exact_code_matches,
        severity_matches=severity_matches,
        clean_llm_calls=clean_llm_calls,
        runtime_seconds=summary.runtime_seconds,
    )
    per_code = compute_per_code_stats(results_by_id, labels)
    all_passed = all(m.passed is not False for m in metrics)

    return EvalReport(
        mode="engine",
        generated_at=datetime.now(UTC).isoformat(),
        git_commit=_git_commit_sha(),
        model_id="none (deterministic engine)",
        rules_version=DEFAULT_TOLERANCE_CONFIG.rules_version,
        taxonomy_version=DEFAULT_PRIORITY_CONFIG.taxonomy_version,
        metrics=metrics,
        per_code=per_code,
        failures=tuple(failures),
        all_gates_passed=all_passed,
    )
