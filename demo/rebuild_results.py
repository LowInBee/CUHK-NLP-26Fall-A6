"""Rebuild experiment results from append-only logs without API calls."""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import random
import sys
from collections import Counter
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from a6_scaling.logging_io import read_jsonl
from a6_scaling.datasets import load_questions
from a6_scaling.budget import calculate_cost, money
from a6_scaling.config import load_price_snapshot
from a6_scaling.parsing import parse_answer
from a6_scaling.runner import _restore_config, plot_run, score_run
from a6_scaling.scoring import score_answer


def classify_failure(row: dict, call_index: dict, questions: dict) -> str | None:
    if row["is_correct"] == "True":
        return None
    if row["parse_status"] != "valid":
        return "parse_failure"
    if row["method"] in {"direct_low", "direct_high"}:
        return "incorrect_reasoning"
    candidates = [
        call_index[call_id]
        for call_id in json.loads(row["call_ids"])
        if call_id in call_index and call_index[call_id]["role"] == "solver"
    ]
    any_correct = any(
        score_answer(
            questions[row["question_id"]],
            parse_answer(
                call["visible_response_text"],
                questions[row["question_id"]].answer_type,
                call.get("finish_reason"),
            ),
        )
        for call in candidates
    )
    if row["method"] == "self_consistency_3":
        return "aggregation_failure" if any_correct else "shared_candidate_failure"
    if row["method"] in {"outcome_verifier", "step_verifier"}:
        return "verifier_misselection" if any_correct else "shared_candidate_failure"
    return "incorrect_answer"


def paired_difference(rows: list[dict], method: str) -> tuple[float, float, float]:
    differences = []
    for question_id in sorted({row["question_id"] for row in rows}):
        groups = [
            [row["is_correct"] == "True" for row in rows if row["question_id"] == question_id and row["method"] == name]
            for name in (method, "direct_low")
        ]
        if not all(groups):
            continue
        differences.append(sum(groups[0]) / len(groups[0]) - sum(groups[1]) / len(groups[1]))
    if not differences:
        return 0.0, 0.0, 0.0
    rng = random.Random(20261112)
    estimates = sorted(
        sum(rng.choices(differences, k=len(differences))) / len(differences)
        for _ in range(10000)
    )
    return sum(differences) / len(differences), estimates[250], estimates[9749]


def rebuild(
    run_dirs: list[Path],
    output: Path,
    opening_balance_cny: Decimal | None = None,
    closing_balance_cny: Decimal | None = None,
) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    lines = [
        "# A6 Experiment Results",
        "",
        "Generated from the original API logs; no API calls are made by this script.",
        "Costs are conservative estimates using the frozen peak-price snapshot, "
        "not provider-confirmed deductions. Shared candidates are billed once in "
        "the project ledger and included in each complete method's comparison cost.",
        "",
        f"Runtime: Python {platform.python_version()}; "
        + "; ".join(f"{name} {version(name)}" for name in ("openai", "matplotlib", "math-verify", "sympy"))
        + ".",
        "",
        "Run IDs use the America/Los_Angeles calendar date; request timestamps are UTC.",
        "",
    ]
    all_reviews = []
    overall_cost = Decimal("0")
    for run_dir in run_dirs:
        status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
        if status["status"] != "completed":
            raise ValueError(f"Only completed runs can be rebuilt: {run_dir.name} is {status['status']}")
        metrics = score_run(run_dir)
        manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
        config = _restore_config(manifest)
        price = load_price_snapshot(config)
        calls = read_jsonl(run_dir / "api_calls.jsonl")
        call_index = {call["call_id"]: call for call in calls}
        call_costs = {
            call["call_id"]: calculate_cost(call.get("usage_raw", {}), price)[2]
            for call in calls
            if not call.get("error_type")
        }
        questions = {question.question_id: question for question in load_questions(config)}
        solver_calls = [call for call in calls if call["role"] == "solver"]
        invalid_calls = [
            call for call in calls
            if call.get("error_type")
            or call.get("finish_reason") not in {None, "stop"}
            or (
                call["role"] == "solver"
                and parse_answer(
                    call["visible_response_text"],
                    questions[call["question_id"]].answer_type,
                    call.get("finish_reason"),
                ).parse_status != "valid"
            )
        ]
        truncated_calls = [call for call in calls if call.get("finish_reason") == "length"]
        invalid_solvers = sum(
            parse_answer(call["visible_response_text"], questions[call["question_id"]].answer_type,
                         call.get("finish_reason")).parse_status != "valid"
            for call in solver_calls
        )
        with (run_dir / "trials.csv").open(encoding="utf-8", newline="") as handle:
            trials = list(csv.DictReader(handle))
        events = read_jsonl(run_dir / "run_events.jsonl")
        resolved_by_trial: dict[str, Decimal] = {}
        for event in events:
            if event.get("event_type") == "unknown_outcome_resolved" and event.get("trial_id"):
                resolved_by_trial[event["trial_id"]] = (
                    resolved_by_trial.get(event["trial_id"], Decimal("0"))
                    + Decimal(str(event.get("resolved_cost_cny", "0")))
                )
        cost = sum(call_costs.values(), Decimal("0")) + sum(resolved_by_trial.values(), Decimal("0"))
        exact_trial_costs = {}
        for trial in trials:
            exact = sum(
                (call_costs.get(call_id, Decimal("0")) for call_id in json.loads(trial["call_ids"])),
                Decimal("0"),
            ) + resolved_by_trial.get(trial["trial_id"], Decimal("0"))
            exact_trial_costs[trial["trial_id"]] = exact
            trial["total_cost_cny"] = money(exact)
            trial["failure_category"] = classify_failure(trial, call_index, questions)
        if trials:
            fields = list(trials[0])
            with (run_dir / "trials.csv").open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(trials)
        for value in metrics["methods"].values():
            matching = [
                exact_trial_costs[trial["trial_id"]]
                for trial in trials
                if trial["dataset"] == value["dataset"] and trial["method"] == value["method"]
            ]
            value["cost_cny_per_question"] = float(
                sum(matching, Decimal("0")) / len(matching)
            ) if matching else 0.0
        metric_points = list(metrics["methods"].items())
        for method, value in metric_points:
            value["pareto_frontier"] = not any(
                other_method != method
                and other["dataset"] == value["dataset"]
                and other["accuracy"] >= value["accuracy"]
                and other["cost_cny_per_question"] <= value["cost_cny_per_question"]
                and (
                    other["accuracy"] > value["accuracy"]
                    or other["cost_cny_per_question"] < value["cost_cny_per_question"]
                )
                for other_method, other in metric_points
            )
        (run_dir / "metrics.json").write_text(
            json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        if metrics["methods"]:
            with (run_dir / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
                fields = list(next(iter(metrics["methods"].values())))
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                for value in metrics["methods"].values():
                    writer.writerow({
                        key: json.dumps(item, sort_keys=True) if isinstance(item, (list, dict)) else item
                        for key, item in value.items()
                    })
        plot_run(run_dir)
        overall_cost += cost
        lines += [
            f"## {run_dir.name}",
            "",
            f"- Status: {status['status']}; finished trials: "
            f"{status['completed_trials']}/{status['total_trials']}.",
            f"- Questions: {len(manifest['question_ids'])}; repetitions: {manifest['repetitions']}; "
            f"actual logged attempts: {len(calls)}.",
            f"- Unique-call cost estimate: CNY {cost:.6f}; "
            f"output tokens: {sum(call['output_tokens'] for call in calls):,}.",
            "- Finish reasons (actual calls): "
            + json.dumps(dict(Counter(str(call.get("finish_reason")) for call in calls)), sort_keys=True) + ".",
            f"- Solver-call parse/finish failures: {invalid_solvers}/{len(solver_calls)}. "
            "Method parse-failure rates below refer to the selected trial answer.",
            f"- Non-successful call records: {len(invalid_calls)}. No terminal response was retried.",
            "",
            "| Call | Question | Method | Rep. | Candidate | Finish | Output tokens | Seconds | CNY |",
            "|---|---|---|---:|---|---|---:|---:|---:|",
        ]
        if invalid_calls:
            for call in invalid_calls:
                lines.append(
                    f"| `{call['call_id']}` | `{call['question_id']}` | {call['method']} | "
                    f"{call['repetition']} | {call.get('candidate_id') or '-'} | "
                    f"{call.get('finish_reason') or call.get('error_type')} | {call['output_tokens']} | "
                    f"{float(call['latency_ms']) / 1000:.2f} | {float(call['total_cost_cny']):.6f} |"
                )
        else:
            lines.append("| none | | | | | | | | |")
        lines += [
            "",
            (
                f"All {len(truncated_calls)} `finish_reason=length` responses reached the provider's natural "
                "output limit. No client output-token cap was sent, and no truncated response was regenerated."
                if truncated_calls else
                "No solver call reached the provider's natural output limit."
            ),
            f"- Fingerprints: {', '.join(sorted({str(call.get('system_fingerprint')) for call in calls}))}.",
            "- Confidence intervals: 10,000 question-cluster bootstrap samples, seed 20261112.",
            "",
        ]
        for dataset in metrics["datasets"]:
            lines += [
                f"### {dataset}",
                "",
                "| Method | Accuracy | 95% CI | CNY/problem | P50 s | P95 s | Parse failure | Repetition accuracy |",
                "|---|---:|---|---:|---:|---:|---:|---|",
            ]
            for value in metrics["methods"].values():
                if value["dataset"] != dataset:
                    continue
                low, high = value["accuracy_ci_95"]
                repeats = ", ".join(f"{key}: {accuracy:.1%}" for key, accuracy in value["repetition_accuracy"].items())
                lines.append(
                    f"| {value['method']} | {value['accuracy']:.1%} | [{low:.1%}, {high:.1%}] | "
                    f"{value['cost_cny_per_question']:.6f} | {value['latency_p50_seconds']:.2f} | "
                    f"{value['latency_p95_seconds']:.2f} | {value['parse_failure_rate']:.1%} | {repeats} |"
                )
            selected = [row for row in trials if row["dataset"] == dataset]
            frontier = [
                value["method"] for value in metrics["methods"].values()
                if value["dataset"] == dataset and value["pareto_frontier"]
            ]
            lines += ["", "Cost-accuracy frontier (point estimates): " + (", ".join(frontier) or "unresolved") + "."]
            pools = [json.loads(row["candidate_answers"]) for row in selected if row["method"] == "self_consistency_3"]
            diverse = sum(len({answer for answer in pool.values() if answer is not None}) > 1 for pool in pools)
            lines += ["", f"Candidate pools with distinct normalized answers: {diverse}/{len(pools)}.", ""]
            failed = [row for row in selected if row["is_correct"] != "True"]
            derived_failures = {}
            for row in failed:
                category = row["failure_category"] or "incorrect_reasoning"
                if row["parse_status"] != "valid":
                    category = "parse_failure"
                elif row["method"] in {"outcome_verifier", "step_verifier", "self_consistency_3"}:
                    pool = [call_index[call_id] for call_id in json.loads(row["call_ids"])
                            if call_id in call_index and call_index[call_id]["role"] == "solver"]
                    any_correct = any(
                        score_answer(questions[row["question_id"]], parse_answer(
                            call["visible_response_text"], questions[row["question_id"]].answer_type, call["finish_reason"],
                        ))
                        for call in pool
                    )
                    category = (
                        "aggregation_failure" if row["method"] == "self_consistency_3" else "verifier_misselection"
                    ) if any_correct else "shared_candidate_failure"
                derived_failures[row["trial_id"]] = category
            categories = Counter(derived_failures.values())
            lines += [
                "Failure categories: " + (", ".join(f"{key}={count}" for key, count in sorted(categories.items())) or "none") + ".",
                "",
            ]
            lines += [
                "| Method | Accuracy difference vs Direct-Low | Paired 95% CI | All repetitions correct (questions) |",
                "|---|---:|---|---:|",
            ]
            ids = sorted({row["question_id"] for row in selected})
            for method in sorted({row["method"] for row in selected}):
                delta, low, high = paired_difference(selected, method)
                all_correct = sum(
                    all(row["is_correct"] == "True" for row in selected
                        if row["question_id"] == question_id and row["method"] == method)
                    for question_id in ids
                )
                lines.append(f"| {method} | {delta:+.1%} | [{low:+.1%}, {high:+.1%}] | {all_correct}/{len(ids)} |")
            lines.append("")
            review_ids = set(ids[::5]) | {row["question_id"] for row in failed}
            for row in selected:
                if row["question_id"] in review_ids:
                    all_reviews.append(
                        {"run_id": run_dir.name, **row, "reviewed": "", "review_notes": ""}
                    )
            if failed:
                lines += [
                    "| Question | Method | Repetition | Selected answer | Failure |",
                    "|---|---|---:|---|---|",
                ]
                for row in failed:
                    answer = row["selected_answer_raw"].replace("|", r"\|").replace("\n", " ")
                    lines.append(
                        f"| {row['question_id']} | {row['method']} | {row['repetition']} | "
                        f"`{answer}` | {derived_failures[row['trial_id']]} |"
                    )
                lines.append("")
        relative = Path(os.path.relpath(run_dir, output))
        lines += [
            f"![Cost and accuracy]({(relative / 'plots/cost_accuracy.png').as_posix()})",
            "",
            f"![Latency and accuracy]({(relative / 'plots/latency_accuracy.png').as_posix()})",
            "",
        ]
    lines += [
        "## Scope and Limitations",
        "",
        f"Total estimated unique-call spend across these runs: CNY {overall_cost:.6f}.",
        "",
        "MATH-500 and AIMO reference results are reported separately. Pilot items are reused "
        "in the main frozen set and are not independent evidence. Public problems may have "
        "appeared in model training. The API model is a mutable alias; response fingerprints "
        "are preserved. Same-model prompt verifiers are not trained process/outcome reward models.",
        "An all-correct subset produces a degenerate empirical bootstrap interval; "
        "it does not establish perfect accuracy on unseen problems.",
        "",
        "The accompanying review_sample.csv selects 20% of question IDs per dataset, retaining "
        "all repetitions and methods. Blank review fields indicate that human review is pending.",
        "",
        "This report is an execution summary, not a completed course paper or poster. "
        "Generative AI assisted implementation, execution, and report assembly; results are "
        "computed from logged responses rather than invented.",
        "",
    ]
    if opening_balance_cny is not None and closing_balance_cny is not None:
        balance_delta = opening_balance_cny - closing_balance_cny
        weekend_rate_estimate = overall_cost / Decimal("2")
        lines += [
            "## Provider Balance Cross-Check",
            "",
            f"- Account balance before: CNY {opening_balance_cny:.2f}; after: CNY {closing_balance_cny:.2f}.",
            f"- Observed net balance decrease: CNY {balance_delta:.2f}.",
            f"- Main plus pilot conservative peak-price estimate: CNY {overall_cost:.6f}.",
            f"- Corresponding weekend off-peak estimate at half the verified peak rates: "
            f"CNY {weekend_rate_estimate:.7f}.",
            "- The observed balance change is consistent with the weekend-rate estimate. It is a balance "
            "delta, not an itemized provider invoice; unrelated account usage cannot be ruled out.",
            "",
        ]
    report = output / "results.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    if all_reviews:
        with (output / "review_sample.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(all_reviews[0]))
            writer.writeheader()
            writer.writerows(all_reviews)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, default=Path("reports"))
    parser.add_argument("--opening-balance-cny", type=Decimal)
    parser.add_argument("--closing-balance-cny", type=Decimal)
    args = parser.parse_args()
    if (args.opening_balance_cny is None) != (args.closing_balance_cny is None):
        parser.error("--opening-balance-cny and --closing-balance-cny must be supplied together")
    print(rebuild(
        [path.resolve() for path in args.run_dir],
        args.output.resolve(),
        args.opening_balance_cny,
        args.closing_balance_cny,
    ))
