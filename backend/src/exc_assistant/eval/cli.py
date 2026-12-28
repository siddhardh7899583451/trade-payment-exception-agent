"""CLI entry point for running deterministic & scripted workflow evaluations."""

import argparse
import os
import sys
from pathlib import Path

from exc_assistant.eval.engine_eval import evaluate_engine
from exc_assistant.eval.reporter import render_markdown, write_markdown_report
from exc_assistant.eval.robustness_eval import evaluate_robustness
from exc_assistant.eval.workflow_eval import evaluate_workflow_live, evaluate_workflow_scripted


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Exception Assistant evaluation harness")
    parser.add_argument(
        "--mode",
        choices=["engine", "workflow", "robustness"],
        default="engine",
        help="Evaluation layer",
    )
    parser.add_argument(
        "--llm",
        choices=["scripted", "live"],
        default="scripted",
        help="LLM mode for workflow eval",
    )
    parser.add_argument("--model", type=str, default=None, help="Pinned model ID for live eval (or EXC_LLM_MODEL)")
    parser.add_argument("--data", type=Path, default=Path("data/generated"))
    parser.add_argument("--xsd", type=Path, default=Path("data/xsd"))
    parser.add_argument("--markdown", type=Path, default=None)
    parser.add_argument("--gate", action="store_true", help="Exit non-zero if any gate fails")
    args = parser.parse_args()

    if args.mode == "engine":
        report = evaluate_engine(data_dir=args.data, xsd_dir=args.xsd)
    elif args.mode == "robustness":
        report = evaluate_robustness(data_dir=args.data, xsd_dir=args.xsd)
    elif args.llm == "scripted":
        report = evaluate_workflow_scripted(data_dir=args.data, xsd_dir=args.xsd)
    else:
        model_id = args.model or os.getenv("EXC_LLM_MODEL", "")
        if not model_id:
            print("Error: --model or EXC_LLM_MODEL must be set for live workflow eval.")
            sys.exit(2)
        report = evaluate_workflow_live(model_id=model_id, data_dir=args.data, xsd_dir=args.xsd)

    md = render_markdown(report)
    print(md)

    if args.markdown is not None:
        write_markdown_report(report, args.markdown)

    if args.gate and not report.all_gates_passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
