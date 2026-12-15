from __future__ import annotations

import json
from collections import defaultdict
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
    datasets = metrics.get("datasets", []) or ["unknown"]
    observed = [value for value in methods.values() if value.get("observed_count", 1) > 0]
    use_usd = bool(observed) and all(value.get("cost_usd_per_question") is not None for value in observed)
    cost_metric = "cost_usd_per_question" if use_usd else "cost_cny_per_question"
    cost_label = "USD per question (converted cost estimate)" if use_usd else "CNY per question (cost estimate)"
    mock = metrics.get("mock_api", False)
    if mock and use_usd:
        cost_label = "USD per question (mock/test FX estimate; not a market rate)"
    frontier_valid = metrics.get(
        "pareto_frontier_valid", metrics.get("status") == "completed" and not metrics.get("cost_unresolved"),
    )

    def title(dataset):
        suffix = " (MOCK / synthetic)" if mock else ""
        if metrics.get("cost_unresolved"):
            suffix += " (cost unresolved)"
        elif not metrics.get("run_completed", metrics.get("status") == "completed"):
            suffix += " (incomplete run)"
        return dataset + suffix

    def finish(figure, filename):
        figure.tight_layout()
        path = output_dir / filename
        figure.savefig(path, dpi=160)
        plt.close(figure)
        return path

    def save(metric, xlabel, filename):
        figure, axes = plt.subplots(1, len(datasets), figsize=(7 * len(datasets), 5), squeeze=False)
        for axis, dataset in zip(axes[0], datasets):
            selected = [value for value in observed if value["dataset"] == dataset and value.get(metric) is not None]
            matrix = defaultdict(list)
            legacy = []
            for value in selected:
                if metrics.get("matrix") and value.get("solver_effort") and value.get("verifier_strength"):
                    matrix[value["verifier_strength"]].append(value)
                else:
                    legacy.append(value)
            strength_order = {"none": 0, "outcome": 1, "step": 2}
            effort_order = {"none": 0, "low": 1, "high": 2}
            for index, strength in enumerate(sorted(matrix, key=lambda name: (strength_order.get(name, 3), name))):
                values = sorted(matrix[strength], key=lambda value: (
                    effort_order.get(value["solver_effort"], 3), value["solver_effort"], value["method"],
                ))
                color = f"C{index % 10}"
                # Connect the reasoning-effort axis only within one verifier strength.
                axis.plot(
                    [value[metric] for value in values], [value["accuracy"] * 100 for value in values],
                    color=color, linewidth=1.4, alpha=0.85, label=f"Verifier: {strength}",
                )
                for value in values:
                    effort = value["solver_effort"]
                    axis.errorbar(
                        [value[metric]], [value["accuracy"] * 100],
                        yerr=[[error * 100] for error in value["accuracy_ci_95_error"]],
                        fmt={"none": "^", "low": "o", "high": "s"}.get(effort, "D"),
                        color=color, capsize=3, alpha=0.85,
                    )
                    axis.annotate(effort, (value[metric], value["accuracy"] * 100),
                                  xytext=(5, 5), textcoords="offset points", fontsize=8)
            for index, value in enumerate(legacy):
                axis.errorbar(
                    [value[metric]], [value["accuracy"] * 100],
                    yerr=[[error * 100] for error in value["accuracy_ci_95_error"]],
                    fmt=["o", "s", "^", "D", "P"][index % 5],
                    capsize=3, label=value["method"], alpha=0.85,
                )
            if metric == cost_metric and frontier_valid:
                frontier = sorted(
                    [value for value in selected if value.get("pareto_frontier")],
                    key=lambda value: value[metric],
                )
                axis.plot(
                    [value[metric] for value in frontier],
                    [value["accuracy"] * 100 for value in frontier],
                    color="black", linestyle=":", linewidth=1,
                )
            if not selected:
                axis.text(0.5, 0.5, "No observed trials", transform=axis.transAxes, ha="center")
            axis.set_xlabel(xlabel)
            axis.set_ylabel("Final selected-answer accuracy (%)")
            axis.set_ylim(0, 105)
            axis.set_title(title(dataset))
            axis.grid(True, alpha=0.25)
            if selected:
                axis.legend(loc="lower left", fontsize=8)
        return finish(figure, filename)

    paths = [
        save(cost_metric, cost_label, "cost_accuracy.png"),
        save("latency_p50_seconds", "P50 latency (seconds per question)", "latency_accuracy.png"),
    ]
    figure, axes = plt.subplots(1, len(datasets), figsize=(7 * len(datasets), 5), squeeze=False)
    for axis, dataset in zip(axes[0], datasets):
        selected = [value for value in observed if value["dataset"] == dataset]
        ticks = set()
        plotted = False
        for value in selected:
            estimates = value.get("pass_at_k") or {}
            ks = sorted(int(k) for k in estimates)
            ticks.update(ks)
            if not any(estimate is not None for estimate in estimates.values()):
                continue
            axis.plot(
                ks, [estimates[str(k)] * 100 if estimates[str(k)] is not None else float("nan") for k in ks],
                marker="o", label=value["method"], alpha=0.85,
            )
            plotted = True
        if not plotted:
            axis.text(0.5, 0.5, "No complete candidate correctness data", transform=axis.transAxes, ha="center")
        axis.set_xticks(sorted(ticks) or [1, 2, 3])
        axis.set_xlabel("k candidates")
        axis.set_ylabel("Oracle pass@k (%) - not selection accuracy")
        axis.set_ylim(0, 105)
        axis.set_title("Oracle candidate coverage: " + title(dataset))
        axis.grid(True, alpha=0.25)
        if plotted:
            axis.legend(loc="lower right", fontsize=8)
    paths.append(finish(figure, "pass_at_k.png"))
    return paths
