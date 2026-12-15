from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

from .config import load_config
from .datasets import freeze_data
from .logging_io import append_event, read_status, write_status
from .plots import plot_metrics
from .runner import plot_run, reproduce_run, resume_run, run_new, score_run, status_summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="a6_scaling")
    sub = parser.add_subparsers(dest="command", required=True)

    freeze = sub.add_parser("freeze-data")
    freeze.add_argument("--config", required=True)
    freeze.add_argument("--input-questions", required=True)
    freeze.add_argument("--input-answers", required=True)
    freeze.add_argument("--force", action="store_true")

    validate = sub.add_parser("validate-config")
    validate.add_argument("--config", required=True)

    run = sub.add_parser("run")
    run.add_argument("--config", required=True)
    run.add_argument("--run-id", required=True)

    resume = sub.add_parser("resume")
    resume.add_argument("--run-dir", required=True)
    resume.add_argument("--confirm-budget", action="store_true")
    resume.add_argument("--resolve-unknown", choices=("skip", "retry"))
    resume.add_argument("--resolved-cost-cny")
    resume.add_argument("--accept-duplicate-charge-risk", action="store_true")

    reproduce = sub.add_parser("reproduce")
    reproduce.add_argument("--run-dir", required=True)
    reproduce.add_argument("--output", required=True)

    for name in ("score", "plot", "status"):
        command = sub.add_parser(name)
        command.add_argument("--run-dir", required=True)
    return parser


def _resolve_unknown(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    if not args.resolved_cost_cny:
        raise ValueError("--resolved-cost-cny is required")
    cost = Decimal(args.resolved_cost_cny)
    if cost < 0:
        raise ValueError("resolved cost must be non-negative")
    status = read_status(run_dir)
    active = [item for item in status.get("active_calls", []) if item.get("state") in {"requesting", "unknown_outcome"}]
    if not active:
        raise ValueError("No unknown outcome is awaiting resolution")
    if args.resolve_unknown == "retry" and not args.accept_duplicate_charge_risk:
        raise ValueError("Retry requires --accept-duplicate-charge-risk")
    target = active[0]
    trials_path = run_dir / "trials_state.json"
    state = json.loads(trials_path.read_text(encoding="utf-8"))
    for trial in state["trials"]:
        if trial["trial_id"] == target["trial_id"]:
            if args.resolve_unknown == "skip":
                trial["trial_status"] = "failed"
                trial["failure_category"] = "unknown_outcome_resolved_skip"
            else:
                trial["trial_status"] = "pending"
                trial["failure_category"] = None
    trials_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    status["active_calls"] = [item for item in status["active_calls"] if item["call_id"] != target["call_id"]]
    status["unknown_cost_cny"] = "0"
    status["unknown_cost_resolved"] = True
    status["total_cost_cny"] = str(Decimal(status.get("total_cost_cny", "0")) + cost)
    status["status"] = "interrupted"
    write_status(run_dir, status)
    append_event(
        run_dir,
        "unknown_outcome_resolved",
        trial_id=target["trial_id"],
        call_id=target["call_id"],
        resolved_cost_cny=str(cost),
        operator_decision=args.resolve_unknown,
        duplicate_charge_risk_accepted=bool(args.accept_duplicate_charge_risk),
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "freeze-data":
            path = freeze_data(load_config(args.config), args.input_questions, args.input_answers, args.force)
            print(path)
        elif args.command == "validate-config":
            config = load_config(args.config)
            from .datasets import load_questions

            load_questions(config)
            print(json.dumps(config.effective_without_secrets(), indent=2, sort_keys=True))
        elif args.command == "run":
            run_dir = run_new(args.config, args.run_id)
            status = status_summary(run_dir)
            if status["status"] == "completed":
                plot_run(run_dir)
            print(run_dir)
            return 0 if status["status"] == "completed" else 2
        elif args.command == "resume":
            if args.resolve_unknown:
                _resolve_unknown(args)
            run_dir = resume_run(args.run_dir, args.confirm_budget)
            if status_summary(run_dir)["status"] == "completed":
                plot_run(run_dir)
            print(run_dir)
            return 0 if status_summary(run_dir)["status"] == "completed" else 2
        elif args.command == "reproduce":
            metrics = reproduce_run(args.run_dir, args.output)
            print(json.dumps({"output": str(Path(args.output).resolve()), "methods": metrics["methods"]}, indent=2, sort_keys=True))
        elif args.command == "score":
            print(json.dumps(score_run(args.run_dir), indent=2, sort_keys=True))
        elif args.command == "plot":
            print("\n".join(str(path) for path in plot_metrics(Path(args.run_dir).resolve())))
        elif args.command == "status":
            print(json.dumps(status_summary(args.run_dir), indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        message = re.sub(r"sk-[A-Za-z0-9_-]+", "[redacted]", str(exc))
        print(f"error: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
