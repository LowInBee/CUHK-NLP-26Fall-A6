from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import median
from typing import Any


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    index = (len(values) - 1) * fraction
    lower, upper = math.floor(index), math.ceil(index)
    if lower == upper:
        return values[lower]
    return values[lower] + (values[upper] - values[lower]) * (index - lower)


def pass_at_k(n: int, c: int, k: int) -> float | None:
    """Unbiased oracle pass@k estimate; unavailable when fewer than k candidates exist."""
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (n, c, k)):
        raise ValueError("n, c and k must be integers")
    if n < 0 or not 0 <= c <= n or k < 1:
        raise ValueError("Require n >= 0, 0 <= c <= n and k >= 1")
    if k > n:
        return None
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def _trial_status(row: dict[str, Any]) -> str:
    # Older exported rows may omit status, but already contain final scores.
    return str(row.get("trial_status") or "completed").lower()


def _observed(row: dict[str, Any]) -> bool:
    return _trial_status(row) in {"completed", "failed"}


def _correct(row: dict[str, Any]) -> bool:
    return _trial_status(row) == "completed" and str(row.get("is_correct")).lower() == "true"


def bootstrap_accuracy(
    rows: list[dict[str, Any]],
    method: str,
    dataset: str | None = None,
    reps: int = 10000,
    seed: int = 20261112,
) -> tuple[float, float]:
    selected = [
        row for row in rows
        if row["method"] == method and (dataset is None or row["dataset"] == dataset)
        and _observed(row)
    ]
    clusters: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        clusters[(row.get("dataset", ""), row["question_id"])].append(row)
    if not clusters:
        return 0.0, 0.0
    keys = list(clusters)
    rng = random.Random(seed)
    estimates = []
    for _ in range(reps):
        sample = [clusters[rng.choice(keys)] for _ in keys]
        flat = [row for cluster in sample for row in cluster]
        estimates.append(sum(_correct(row) for row in flat) / len(flat))
    estimates.sort()
    return estimates[int(0.025 * reps)], estimates[int(0.975 * reps) - 1]


def _read_trials(run_dir: Path) -> list[dict[str, Any]]:
    with (run_dir / "trials.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for field in (
            "candidate_ids", "candidate_answers", "call_ids", "candidate_correct",
            "candidate_scores", "verifier_details", "seed",
        ):
            if field in row:
                try:
                    row[field] = json.loads(row[field]) if row[field] else None
                except (TypeError, ValueError):
                    # Malformed/missing candidate evidence cannot support oracle estimates.
                    row[field] = None
    return rows


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _candidate_count(row: dict[str, Any]) -> int | None:
    number = _number(row.get("candidate_count"))
    return int(number) if number is not None and number.is_integer() else None


def _candidate_outcomes(row: dict[str, Any]) -> tuple[int, int] | None:
    outcomes = row.get("candidate_correct")
    n = _candidate_count(row)
    if not isinstance(outcomes, dict) or not n or len(outcomes) != n:
        return None
    if not all(isinstance(value, bool) for value in outcomes.values()):
        return None
    ids = row.get("candidate_ids")
    if ids is not None and (
        not isinstance(ids, list) or len(ids) != n or set(ids) != set(outcomes)
    ):
        return None
    answers = row.get("candidate_answers")
    # A present, unparseable candidate is a failure, not a removed sample.
    c = sum(
        correct and not (isinstance(answers, dict) and candidate in answers
                         and answers[candidate] in (None, ""))
        for candidate, correct in outcomes.items()
    )
    return n, c


def _group_accuracy(rows: list[dict[str, Any]], field: str) -> dict[str, float]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if field in row:
            key = "null" if row[field] is None else str(row[field])
            groups[key].append(row)
    return {key: sum(_correct(row) for row in group) / len(group)
            for key, group in sorted(groups.items())}


def _common(rows: list[dict[str, Any]], field: str) -> Any:
    values = [row.get(field) for row in rows]
    return values[0] if values and all(value == values[0] for value in values) else None


def build_metrics(run_dir: Path) -> dict[str, Any]:
    rows = _read_trials(run_dir)
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    manifest_path = run_dir / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    config = manifest.get("effective_config_without_secrets", {})
    budget = config.get("budget", {})
    usd_per_cny = _number(budget.get("usd_per_cny")) or None
    ks = sorted(set(config.get("matrix", {}).get("pass_k", [1, 2, 3])))
    for k in ks:
        pass_at_k(0, 0, k)  # Validate configured k even if there are no observations.
    datasets = sorted({row["dataset"] for row in rows})
    methods: dict[str, Any] = {}
    for dataset, method in sorted({(row["dataset"], row["method"]) for row in rows}):
        planned = [row for row in rows if row["dataset"] == dataset and row["method"] == method]
        selected = [row for row in planned if _observed(row)]
        label = method if len(datasets) <= 1 else f"{dataset}::{method}"
        correct_count = sum(_correct(row) for row in selected)
        costs = [float(row.get("total_cost_cny") or 0) for row in selected]
        # The run's frozen FX metadata is required; never fabricate zero USD.
        usd_costs = [
            _number(row.get("total_cost_usd"))
            if _number(row.get("total_cost_usd")) is not None else cost * usd_per_cny
            for row, cost in zip(selected, costs)
        ] if usd_per_cny is not None else None
        latencies = [float(row.get("end_to_end_latency_ms") or 0) / 1000 for row in selected]
        inputs = [int(float(row.get("input_tokens") or 0)) for row in selected]
        outputs = [int(float(row.get("output_tokens") or 0)) for row in selected]
        reasoning = [_number(row.get("reasoning_tokens")) for row in selected]
        low, high = bootstrap_accuracy(selected, method, dataset)
        accuracy = correct_count / len(selected) if selected else 0.0
        outcomes = [counts for row in selected if (counts := _candidate_outcomes(row)) is not None]
        pass_samples = {
            str(k): [estimate for n, c in outcomes if (estimate := pass_at_k(n, c, k)) is not None]
            for k in ks
        }
        counts = [_candidate_count(row) for row in planned]
        methods[label] = {
            "dataset": dataset,
            "method": method,
            "strategy": _common(planned, "strategy") or method,
            "solver_effort": _common(planned, "solver_effort"),
            "verifier_strength": _common(planned, "verifier_strength"),
            "candidate_count": counts[0] if counts and all(n == counts[0] for n in counts) else None,
            "completed_count": sum(_trial_status(row) == "completed" for row in planned),
            "failed_count": sum(_trial_status(row) == "failed" for row in planned),
            "observed_count": len(selected),
            "unobserved_count": len(planned) - len(selected),
            "total_count": len(planned),
            "correct_count": correct_count,
            "accuracy": accuracy,
            "accuracy_ci_95": [low, high],
            "accuracy_ci_95_error": [max(0.0, accuracy - low), max(0.0, high - accuracy)],
            "cost_cny_per_question": sum(costs) / len(costs) if costs else 0.0,
            "cost_usd_per_question": sum(usd_costs) / len(usd_costs) if usd_costs else None,
            "cost_cny_per_correct": sum(costs) / correct_count if correct_count else None,
            "cost_usd_per_correct": sum(usd_costs) / correct_count
            if usd_costs is not None and correct_count else None,
            "latency_p50_seconds": median(latencies) if latencies else 0.0,
            "latency_p95_seconds": percentile(latencies, 0.95),
            "input_tokens_per_question": sum(inputs) / len(inputs) if inputs else 0.0,
            "output_tokens_per_question": sum(outputs) / len(outputs) if outputs else 0.0,
            "reasoning_tokens_per_question": sum(reasoning) / len(reasoning)
            if reasoning and all(value is not None for value in reasoning) else None,
            "parse_failure_rate": sum(row.get("parse_status") != "valid" for row in selected)
            / len(selected) if selected else 0.0,
            "repetition_accuracy": _group_accuracy(selected, "repetition"),
            "seed_accuracy": _group_accuracy(selected, "seed"),
            "pass_at_k": {k: sum(values) / len(values) if values else None for k, values in pass_samples.items()},
            "pass_at_k_sample_counts": {k: len(values) for k, values in pass_samples.items()},
        }
    unresolved = (
        not status.get("unknown_cost_resolved", True)
        or (_number(status.get("unknown_cost_cny")) or 0) > 0
        or any(call.get("state") == "unknown_outcome" for call in status.get("active_calls", []))
    )
    run_completed = (
        status.get("status") == "completed" and all(_observed(row) for row in rows)
        and len(rows) == int(status.get("total_trials", len(rows)))
    )
    frontier_valid = run_completed and not unresolved
    points = list(methods.items())
    for method, values in points:
        values["pareto_frontier"] = None if not frontier_valid or not values["observed_count"] else not any(
            other_method != method
            and other["dataset"] == values["dataset"]
            and other["observed_count"] > 0
            and other["accuracy"] >= values["accuracy"]
            and other["cost_cny_per_question"] <= values["cost_cny_per_question"]
            and (other["accuracy"] > values["accuracy"] or other["cost_cny_per_question"] < values["cost_cny_per_question"])
            for other_method, other in points
        )
    metrics = {
        "run_id": status["run_id"],
        "status": status["status"],
        "protocol_version": manifest.get("protocol_version"),
        "matrix": config.get("matrix"),
        "mock_api": bool(config.get("api", {}).get("mock_api", False))
        or manifest.get("price_snapshot", {}).get("source") == "mock",
        "cost_unresolved": unresolved,
        "run_completed": run_completed,
        "pareto_frontier_valid": frontier_valid,
        "accuracy_definition": "Final selected-answer accuracy over completed and failed trials; failed counts as incorrect.",
        "pass_at_k_definition": "Oracle candidate coverage: mean per-question/per-repetition 1-C(n-c,k)/C(n,k), not selected-answer accuracy.",
        "usd_per_cny": usd_per_cny,
        "fx_date": budget.get("fx_date"),
        "fx_source": budget.get("fx_source"),
        "datasets": datasets,
        "methods": methods,
        "completed_count": sum(value["completed_count"] for value in methods.values()),
        "failed_count": sum(value["failed_count"] for value in methods.values()),
        "observed_count": sum(value["observed_count"] for value in methods.values()),
        "unobserved_count": sum(value["unobserved_count"] for value in methods.values()),
    }
    # Historical shared pools make project spend distinct from summed condition costs.
    for field in ("total_cost_cny", "confirmed_cost_cny", "unknown_cost_cny", "prior_spend_cny", "project_total_cny", "project_total_cost_cny"):
        if field in status:
            metrics[field] = status[field]
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if methods:
        with (run_dir / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(next(iter(methods.values()))))
            writer.writeheader()
            for values in methods.values():
                writer.writerow({
                    key: json.dumps(value, sort_keys=True) if isinstance(value, (list, dict)) else value
                    for key, value in values.items()
                })
    return metrics
