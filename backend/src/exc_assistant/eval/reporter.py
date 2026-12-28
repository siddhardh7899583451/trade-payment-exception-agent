"""Markdown & console renderers for EvalReport."""

from pathlib import Path

from exc_assistant.models.audit import EvalReport


def render_markdown(report: EvalReport) -> str:
    lines = [
        f"# Exception Assistant Eval — `{report.mode}`",
        "",
        f"- **Generated:** {report.generated_at}",
        f"- **Git commit:** `{report.git_commit}`",
        f"- **Model:** `{report.model_id}`",
        f"- **Rules version:** `{report.rules_version}`",
        f"- **Taxonomy version:** `{report.taxonomy_version}`",
        f"- **Overall gate status:** **{'PASS' if report.all_gates_passed else 'FAIL'}**",
        "",
        "## Headline Metrics & Gates",
        "",
        "| Metric | Value | Gate | Status |",
        "|---|---:|---|---|",
    ]
    for m in report.metrics:
        status = "—" if m.passed is None else ("PASS" if m.passed else "FAIL")
        lines.append(f"| {m.name} | {m.value} | {m.gate} | {status} |")

    if report.per_code:
        lines.extend(
            [
                "",
                "## Per-Code Breakdown",
                "",
                "| Code | Support | TP | FP | FN | Precision | Recall | F1 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for s in report.per_code:
            lines.append(
                f"| `{s.code}` | {s.support} | {s.tp} | {s.fp} | {s.fn} | "
                f"{s.precision:.4f} | {s.recall:.4f} | {s.f1:.4f} |"
            )

    lines.extend(["", "## Failures", ""])
    if report.failures:
        for f in report.failures:
            lines.append(f"- {f}")
    else:
        lines.append("None.")

    return "\n".join(lines) + "\n"


def write_markdown_report(report: EvalReport, output_path: Path | str) -> None:
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_markdown(report), encoding="utf-8", newline="\n")
