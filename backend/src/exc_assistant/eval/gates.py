"""Hard quality-gate definitions."""

from exc_assistant.models.audit import EvalMetricRow


def build_engine_gates(
    *,
    detected: int,
    total_exceptions: int,
    false_flags: int,
    total_clean: int,
    exact_code_matches: int,
    severity_matches: int,
    clean_llm_calls: int,
    runtime_seconds: float,
) -> tuple[EvalMetricRow, ...]:
    det_rate = (detected / total_exceptions) if total_exceptions else 0.0
    code_acc = (exact_code_matches / total_exceptions) if total_exceptions else 0.0
    sev_acc = (severity_matches / total_exceptions) if total_exceptions else 0.0

    return (
        EvalMetricRow(
            name="Seeded exception detection recall",
            value=f"{detected}/{total_exceptions} ({det_rate * 100:.2f}%)",
            gate="100%",
            passed=(detected == total_exceptions),
        ),
        EvalMetricRow(
            name="False flags on clean controls",
            value=f"{false_flags}/{total_clean}",
            gate="0",
            passed=(false_flags == 0),
        ),
        EvalMetricRow(
            name="Exact exception code-set accuracy",
            value=f"{exact_code_matches}/{total_exceptions} ({code_acc * 100:.2f}%)",
            gate="100%",
            passed=(exact_code_matches == total_exceptions),
        ),
        EvalMetricRow(
            name="Severity accuracy",
            value=f"{severity_matches}/{total_exceptions} ({sev_acc * 100:.2f}%)",
            gate=">=95%",
            passed=(sev_acc >= 0.95),
        ),
        EvalMetricRow(
            name="LLM calls on clean controls",
            value=f"{clean_llm_calls}/{total_clean}",
            gate="0",
            passed=(clean_llm_calls == 0),
        ),
        EvalMetricRow(
            name="Full 126-case engine runtime",
            value=f"{runtime_seconds:.4f} s",
            gate="<5.00 s",
            passed=(runtime_seconds < 5.0),
        ),
    )
