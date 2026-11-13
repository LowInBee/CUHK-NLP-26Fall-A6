from __future__ import annotations

import json
from pathlib import Path


def plot_metrics(run_dir: Path) -> list[Path]:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("matplotlib is required for plot") from exc
    metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    output_dir = run_dir / "plots"
    output_dir.mkdir(parents=True, exist_ok=True)
    methods = metrics.get("methods", {})
    labels = list(methods)
    accuracies = [methods[label]["accuracy"] * 100 for label in labels]
    errors = [
        [
            methods[label]["accuracy_ci_95_error"][0] * 100
            for label in labels
        ],
        [
            methods[label]["accuracy_ci_95_error"][1] * 100
            for label in labels
        ],
    ]
    costs = [methods[label]["cost_cny_per_question"] for label in labels]
    latencies = [methods[label]["latency_p50_seconds"] for label in labels]

    def save(x, xlabel, filename):
        figure, axis = plt.subplots(figsize=(7, 4.5))
        axis.errorbar(x, accuracies, yerr=errors, fmt="o", capsize=3)
        for label, x_value, y_value in zip(labels, x, accuracies):
            axis.annotate(label, (x_value, y_value), fontsize=8, xytext=(4, 4), textcoords="offset points")
        axis.set_xlabel(xlabel)
        axis.set_ylabel("Exact-match accuracy (%)")
        axis.set_ylim(0, 105)
        axis.grid(True, alpha=0.25)
        if metrics.get("cost_unresolved"):
            axis.set_title("Cost unresolved")
        figure.tight_layout()
        path = output_dir / filename
        figure.savefig(path, dpi=160)
        plt.close(figure)
        return path

    return [save(costs, "CNY per question", "cost_accuracy.png"), save(latencies, "P50 latency (seconds per question)", "latency_accuracy.png")]
