import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from a6_scaling.plots import plot_metrics
from a6_scaling.stats import _read_trials, bootstrap_accuracy, build_metrics, pass_at_k


def trial(**changes):
    row = {
        "dataset": "demo", "question_id": "q1", "method": "low__outcome",
        "strategy": "outcome_verifier", "solver_effort": "low", "verifier_strength": "outcome",
        "repetition": 1, "seed": 42, "candidate_count": 3,
        "candidate_ids": ["c1", "c2", "c3"],
        "candidate_answers": {"c1": "4", "c2": "5", "c3": None},
        "candidate_correct": {"c1": True, "c2": False, "c3": False},
        "candidate_scores": {"c1": 0.8, "c2": 0.2, "c3": 0.0},
        "verifier_details": {"selected": "c1", "notes": "quoted, \"text\""},
        "trial_status": "completed", "is_correct": True, "parse_status": "valid",
        "input_tokens": 30, "output_tokens": 60, "reasoning_tokens": 40,
        "total_cost_cny": "3", "total_cost_usd": None, "end_to_end_latency_ms": 2000,
    }
    row.update(changes)
    return row


class PassAtKTests(unittest.TestCase):
    def test_standard_estimator(self):
        for k, expected in ((1, 1 / 3), (2, 2 / 3), (3, 1)):
            with self.subTest(k=k):
                self.assertAlmostEqual(pass_at_k(3, 1, k), expected)
        self.assertIsNone(pass_at_k(3, 1, 4))
        self.assertIsNone(pass_at_k(0, 0, 1))

    def test_all_correct_and_all_wrong(self):
        for k in (1, 2, 3):
            self.assertEqual(pass_at_k(3, 3, k), 1)
            self.assertEqual(pass_at_k(3, 0, k), 0)

    def test_invalid_counts(self):
        for args in ((-1, 0, 1), (3, -1, 1), (3, 4, 1), (3, 1, 0), (3.0, 1, 1), (3, True, 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                pass_at_k(*args)

    def test_bootstrap_resamples_questions_not_seeds(self):
        rows = [trial(seed=1), trial(seed=2, repetition=2, is_correct=False),
                trial(seed=3, trial_status="pending", is_correct=False)]
        self.assertEqual(bootstrap_accuracy(rows, "low__outcome", reps=200), (0.5, 0.5))


class StatsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="a6-stats-")
        self.addCleanup(temporary.cleanup)
        self.run_dir = Path(temporary.name)

    def write_run(self, rows, *, fx=True, status=None, ks=None):
        fields = list(dict.fromkeys(key for row in rows for key in row))
        with (self.run_dir / "trials.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: json.dumps(value) if isinstance(value, (dict, list)) else value
                                 for key, value in row.items()})
        state = {"run_id": "stats-test", "status": "completed", "total_trials": len(rows),
                 "total_cost_cny": "6", "prior_spend_cny": "7", "project_total_cny": "13",
                 "unknown_cost_cny": "0", "unknown_cost_resolved": True}
        state.update(status or {})
        (self.run_dir / "status.json").write_text(json.dumps(state), encoding="utf-8")
        config = {"api": {"mock_api": True}, "matrix": {"pass_k": ks or [1, 2, 3]},
                  "budget": {"usd_per_cny": "0.14", "fx_date": "2026-01-01",
                             "fx_source": "mock test fixture, not a market rate"} if fx else {}}
        (self.run_dir / "run_manifest.json").write_text(
            json.dumps({"protocol_version": 2, "effective_config_without_secrets": config}), encoding="utf-8",
        )

    def test_matrix_metadata_costs_tokens_latency_and_json_csv(self):
        self.write_run([trial(), trial(repetition=2, seed=43, is_correct=False, end_to_end_latency_ms=4000)])
        rows = _read_trials(self.run_dir)
        for field in ("candidate_correct", "candidate_scores", "verifier_details", "candidate_answers"):
            self.assertEqual(rows[0][field], trial()[field])
        self.assertEqual(rows[0]["seed"], 42)
        metrics = build_metrics(self.run_dir)
        value = metrics["methods"]["low__outcome"]
        self.assertEqual(value["accuracy"], 0.5)
        self.assertEqual(value["strategy"], "outcome_verifier")
        self.assertEqual(value["solver_effort"], "low")
        self.assertEqual(value["verifier_strength"], "outcome")
        self.assertEqual(value["candidate_count"], 3)
        self.assertEqual(value["seed_accuracy"], {"42": 1.0, "43": 0.0})
        self.assertEqual(value["repetition_accuracy"], {"1": 1.0, "2": 0.0})
        self.assertEqual(value["input_tokens_per_question"], 30)
        self.assertEqual(value["output_tokens_per_question"], 60)
        self.assertEqual(value["reasoning_tokens_per_question"], 40)
        self.assertEqual(value["latency_p50_seconds"], 3)
        self.assertAlmostEqual(value["latency_p95_seconds"], 3.9)
        self.assertEqual(value["cost_cny_per_question"], 3)
        self.assertAlmostEqual(value["cost_usd_per_question"], 0.42)
        self.assertEqual(value["cost_cny_per_correct"], 6)
        self.assertAlmostEqual(value["cost_usd_per_correct"], 0.84)
        self.assertEqual(value["pass_at_k_sample_counts"], {"1": 2, "2": 2, "3": 2})
        self.assertEqual(metrics["prior_spend_cny"], "7")
        self.assertEqual(metrics["project_total_cny"], "13")
        self.assertEqual(metrics["protocol_version"], 2)
        self.assertEqual(metrics["fx_source"], "mock test fixture, not a market rate")
        with (self.run_dir / "summary.csv").open(encoding="utf-8", newline="") as handle:
            summary = next(csv.DictReader(handle))
        self.assertEqual(json.loads(summary["pass_at_k"]), value["pass_at_k"])
        self.assertEqual(json.loads(summary["seed_accuracy"]), value["seed_accuracy"])
        self.assertEqual(json.loads((self.run_dir / "metrics.json").read_text(encoding="utf-8")), metrics)

    def test_pending_running_unknown_excluded_and_failed_is_wrong(self):
        rows = [trial(), trial(question_id="q2", trial_status="failed", is_correct=True)]
        rows += [trial(question_id=state, trial_status=state, seed=99, is_correct=False,
                       total_cost_cny="900", input_tokens=900, reasoning_tokens=900)
                 for state in ("pending", "running", "unknown", "unknown_outcome")]
        self.write_run(rows, status={"status": "running"})
        metrics = build_metrics(self.run_dir)
        value = metrics["methods"]["low__outcome"]
        self.assertEqual(value["accuracy"], 0.5)
        self.assertEqual(value["completed_count"], 1)
        self.assertEqual(value["failed_count"], 1)
        self.assertEqual(value["observed_count"], 2)
        self.assertEqual(value["unobserved_count"], 4)
        self.assertEqual(value["cost_cny_per_question"], 3)
        self.assertEqual(value["cost_cny_per_correct"], 6)
        self.assertEqual(value["input_tokens_per_question"], 30)
        self.assertEqual(value["reasoning_tokens_per_question"], 40)
        self.assertEqual(value["seed_accuracy"], {"42": 0.5})
        self.assertEqual(value["pass_at_k_sample_counts"]["1"], 2)
        self.assertIsNone(value["pareto_frontier"])
        self.assertFalse(metrics["pareto_frontier_valid"])

    def test_pass_at_k_averages_trials_not_votes_or_pooled_candidates(self):
        rows = [trial(is_correct=False), trial(repetition=2, seed=43, is_correct=False,
                candidate_count=1, candidate_ids=["c1"], candidate_correct={"c1": True})]
        self.write_run(rows, ks=[1, 2, 3, 4])
        value = build_metrics(self.run_dir)["methods"]["low__outcome"]
        self.assertEqual(value["accuracy"], 0)
        self.assertAlmostEqual(value["pass_at_k"]["1"], (1 / 3 + 1) / 2)
        self.assertAlmostEqual(value["pass_at_k"]["2"], 2 / 3)
        self.assertEqual(value["pass_at_k"]["3"], 1)
        self.assertIsNone(value["pass_at_k"]["4"])
        self.assertEqual(value["pass_at_k_sample_counts"], {"1": 2, "2": 1, "3": 1, "4": 0})
        self.assertIsNone(value["cost_cny_per_correct"])
        self.assertIsNone(value["cost_usd_per_correct"])

    def test_only_complete_candidate_maps_are_used_and_parse_failures_are_wrong(self):
        self.write_run([
            trial(candidate_correct={"c1": True, "c2": False}),
            trial(candidate_correct={"c1": True, "c2": False, "other": False}),
            trial(candidate_correct={"c1": "true", "c2": False, "c3": False}),
            trial(candidate_correct={"c1": False, "c2": False, "c3": True}),
        ])
        value = build_metrics(self.run_dir)["methods"]["low__outcome"]
        self.assertEqual(value["pass_at_k_sample_counts"], {"1": 1, "2": 1, "3": 1})
        self.assertEqual(value["pass_at_k"], {"1": 0, "2": 0, "3": 0})

    def test_missing_fx_does_not_invent_usd_even_for_zero_cny(self):
        self.write_run([trial(total_cost_cny="0", total_cost_usd="0")], fx=False)
        value = build_metrics(self.run_dir)["methods"]["low__outcome"]
        self.assertEqual(value["cost_cny_per_question"], 0)
        self.assertEqual(value["cost_cny_per_correct"], 0)
        self.assertIsNone(value["cost_usd_per_question"])
        self.assertIsNone(value["cost_usd_per_correct"])

    def test_explicit_usd_is_used_with_frozen_fx(self):
        self.write_run([trial(total_cost_usd="0.5")])
        value = build_metrics(self.run_dir)["methods"]["low__outcome"]
        self.assertEqual(value["cost_usd_per_question"], 0.5)
        self.assertEqual(value["cost_usd_per_correct"], 0.5)

    def test_legacy_rows_without_new_fields_or_manifest(self):
        row = trial(method="direct_low")
        for field in ("strategy", "solver_effort", "verifier_strength", "candidate_count", "seed",
                      "candidate_correct", "candidate_scores", "verifier_details", "reasoning_tokens", "total_cost_usd"):
            row.pop(field)
        self.write_run([row])
        (self.run_dir / "run_manifest.json").unlink()
        metrics = build_metrics(self.run_dir)
        value = metrics["methods"]["direct_low"]
        self.assertEqual(value["accuracy"], 1)
        self.assertEqual(value["pass_at_k"], {"1": None, "2": None, "3": None})
        self.assertEqual(value["pass_at_k_sample_counts"], {"1": 0, "2": 0, "3": 0})
        self.assertIsNone(value["cost_usd_per_question"])
        self.assertIsNone(value["reasoning_tokens_per_question"])
        self.assertEqual(value["seed_accuracy"], {})
        self.assertTrue(value["pareto_frontier"])

    def test_frontier_requires_completed_run_and_resolved_cost(self):
        for state in ({"status": "running"}, {"unknown_cost_resolved": False}, {"unknown_cost_cny": "1"},
                      {"total_trials": 2}, {"active_calls": [{"state": "unknown_outcome"}]}):
            with self.subTest(state=state):
                self.write_run([trial()], status=state)
                self.assertIsNone(build_metrics(self.run_dir)["methods"]["low__outcome"]["pareto_frontier"])
        self.write_run([trial(trial_status="pending")])
        value = build_metrics(self.run_dir)["methods"]["low__outcome"]
        self.assertEqual(value["observed_count"], 0)
        self.assertIsNone(value["pareto_frontier"])
        self.assertIsNone(value["cost_cny_per_correct"])
        self.assertIsNone(value["cost_usd_per_question"])

    def test_frontiers_are_dataset_local_and_keep_existing_labels(self):
        self.write_run([trial(), trial(method="high__outcome", solver_effort="high", total_cost_cny="4"),
                        trial(dataset="other", total_cost_cny="0")])
        methods = build_metrics(self.run_dir)["methods"]
        self.assertTrue(methods["demo::low__outcome"]["pareto_frontier"])
        self.assertFalse(methods["demo::high__outcome"]["pareto_frontier"])
        self.assertTrue(methods["other::low__outcome"]["pareto_frontier"])

    def test_plot_files_axes_matrix_order_and_mock_labels(self):
        from matplotlib.figure import Figure

        rows = [trial(method=f"{effort}__{strength}", solver_effort=effort, verifier_strength=strength,
                      total_cost_cny="2" if effort == "low" else "1")
                for effort in ("high", "low") for strength in ("none", "outcome", "step")]
        snapshots = {}
        original = Figure.savefig

        def capture(figure, path, **kwargs):
            axis = figure.axes[0]
            snapshots[Path(path).name] = {
                "xlabel": axis.get_xlabel(), "ylabel": axis.get_ylabel(), "title": axis.get_title(),
                "lines": {line.get_label(): list(line.get_xdata()) for line in axis.get_lines()},
                "annotations": [text.get_text() for text in axis.texts],
            }
            return original(figure, path, **kwargs)

        for fx in (True, False):
            with self.subTest(fx=fx):
                self.write_run(rows, fx=fx)
                build_metrics(self.run_dir)
                with patch.object(Figure, "savefig", capture):
                    paths = plot_metrics(self.run_dir)
                self.assertEqual({path.name for path in paths}, {"cost_accuracy.png", "latency_accuracy.png", "pass_at_k.png"})
                self.assertTrue(all(path.stat().st_size > 1000 for path in paths))
                cost = snapshots["cost_accuracy.png"]
                self.assertIn("USD" if fx else "CNY", cost["xlabel"])
                self.assertIn("MOCK", cost["title"])
                self.assertIn("selected-answer", cost["ylabel"])
                self.assertEqual(set(cost["annotations"]), {"low", "high"})
                for strength in ("none", "outcome", "step"):
                    points = cost["lines"][f"Verifier: {strength}"]
                    self.assertGreater(points[0], points[1])  # Effort order, not cost order.
                self.assertIn("not selection accuracy", snapshots["pass_at_k.png"]["ylabel"])
                self.assertIn("low__outcome", snapshots["pass_at_k.png"]["lines"])


if __name__ == "__main__":
    unittest.main()
