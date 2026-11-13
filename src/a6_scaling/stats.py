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
    ]
    clusters: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        clusters[row["question_id"]].append(row)
    if not clusters:
        return 0.0, 0.0
    keys = list(clusters)
    rng = random.Random(seed)
    estimates = []
    for _ in range(reps):
        sample = [clusters[rng.choice(keys)] for _ in keys]
        flat = [row for cluster in sample for row in cluster]
        estimates.append(sum(int(str(row["is_correct"]).lower() == "true") for row in flat) / len(flat))
    estimates.sort()
    return estimates[int(0.025 * reps)], estimates[int(0.975 * reps) - 1]


def _read_trials(run_dir: Path) -> list[dict[str, Any]]:
    with (run_dir / "trials.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def build_metrics(run_dir: Path) -> dict[str, Any]:
    rows = _read_trials(run_dir)
    datasets = sorted({row["dataset"] for row in rows})
    methods: dict[str, Any] = {}
    for dataset, method in sorted({(row["dataset"], row["method"]) for row in rows}):
        selected = [row for row in rows if row["dataset"] == dataset and row["method"] == method]
        label = method if len(datasets) <= 1 else f"{dataset}::{method}"
        accuracies = [str(row["is_correct"]).lower() == "true" for row in selected]
        costs = [float(row.get("total_cost_cny") or 0) for row in selected]
        latencies = [float(row.get("end_to_end_latency_ms") or 0) / 1000 for row in selected]
        inputs = [int(float(row.get("input_tokens") or 0)) for row in selected]
        outputs = [int(float(row.get("output_tokens") or 0)) for row in selected]
        low, high = bootstrap_accuracy(rows, method, dataset)
        accuracy = sum(accuracies) / len(accuracies) if accuracies else 0.0
        methods[label] = {
            "dataset": dataset,
            "method": method,
            "accuracy": accuracy,
            "accuracy_ci_95": [low, high],
            "accuracy_ci_95_error": [
                max(0.0, accuracy - low),
                max(0.0, high - accuracy),
            ],
            "cost_cny_per_question": sum(costs) / len(costs) if costs else 0.0,
            "latency_p50_seconds": median(latencies) if latencies else 0.0,
            "latency_p95_seconds": percentile(latencies, 0.95),
            "input_tokens_per_question": sum(inputs) / len(inputs) if inputs else 0.0,
            "output_tokens_per_question": sum(outputs) / len(outputs) if outputs else 0.0,
            "parse_failure_rate": sum(row.get("parse_status") != "valid" for row in selected) / len(selected) if selected else 0.0,
            "repetition_accuracy": {
                repetition: sum(str(row["is_correct"]).lower() == "true" for row in selected if row["repetition"] == repetition)
                / max(1, sum(row["repetition"] == repetition for row in selected))
                for repetition in sorted({row["repetition"] for row in selected})
            },
        }
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    unresolved = not status.get("unknown_cost_resolved", True)
    points = list(methods.items())
    for method, values in points:
        values["pareto_frontier"] = None if unresolved else not any(
            other_method != method
            and other["dataset"] == values["dataset"]
            and other["accuracy"] >= values["accuracy"]
            and other["cost_cny_per_question"] <= values["cost_cny_per_question"]
            and (other["accuracy"] > values["accuracy"] or other["cost_cny_per_question"] < values["cost_cny_per_question"])
            for other_method, other in points
        )
    metrics = {
        "run_id": status["run_id"],
        "status": status["status"],
        "cost_unresolved": unresolved,
        "datasets": datasets,
        "methods": methods,
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metrics
