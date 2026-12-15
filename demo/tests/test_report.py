import csv
import json
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from a6_scaling.runner import run_new
from demo.rebuild_results import classify_failure, paired_difference, rebuild
from a6_scaling.parsing import parse_answer
from a6_scaling.schemas import Question


class ReportTests(unittest.TestCase):
    def test_failure_categories_distinguish_reasoning_and_parsing(self):
        question = Question("math500", "q1", "2 + 2?", "4", answer_type="math")
        call_index = {"c1": {"role": "solver", "visible_response_text": "FINAL_ANSWER: 3", "finish_reason": "stop"}}
        wrong = {
            "is_correct": "False", "parse_status": "valid", "method": "direct_low",
            "question_id": "q1", "call_ids": '["c1"]',
        }
        self.assertEqual(classify_failure(wrong, call_index, {"q1": question}), "incorrect_reasoning")
        wrong["parse_status"] = parse_answer("No answer").parse_status
        self.assertEqual(classify_failure(wrong, call_index, {"q1": question}), "parse_failure")

    def test_running_experiment_cannot_be_rebuilt(self):
        root = Path(__file__).resolve().parents[2]
        run_dir = root / "demo" / ".tmp" / f"report-running-{uuid.uuid4().hex[:8]}"
        run_dir.mkdir(parents=True)
        (run_dir / "status.json").write_text(json.dumps({"status": "running"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Only completed runs"):
            rebuild([run_dir], run_dir / "report")

    def test_paired_difference_preserves_question_clusters(self):
        rows = [
            {"question_id": "q1", "method": method, "is_correct": correct}
            for method, correct in (("direct_low", "False"), ("direct_high", "True"))
            for _ in range(3)
        ]
        self.assertEqual(paired_difference(rows, "direct_high"), (1.0, 1.0, 1.0))

    def test_rebuild_is_offline_and_creates_a_review_sample(self):
        root = Path(__file__).resolve().parents[2]
        run_dir = run_new(root / "configs" / "dev.toml", f"unittest-report-{uuid.uuid4().hex[:8]}")
        output = root / "demo" / ".tmp" / f"report-{uuid.uuid4().hex[:8]}"
        with patch("a6_scaling.runner.build_client", side_effect=AssertionError("Rebuild must be offline")):
            report = rebuild([run_dir], output, Decimal("1.00"), Decimal("0.50"))
        self.assertIn("100.0%", report.read_text(encoding="utf-8"))
        self.assertIn("Observed net balance decrease: CNY 0.50.", report.read_text(encoding="utf-8"))
        rebuilt_cost = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
        self.assertEqual(rebuilt_cost["methods"]["direct_low"]["cost_cny_per_question"], 0.0)
        self.assertIn('"stop": 34', report.read_text(encoding="utf-8"))
        self.assertIn("Solver-call parse/finish failures: 0/22", report.read_text(encoding="utf-8"))
        with (output / "review_sample.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(row["reviewed"] == "" for row in rows))


if __name__ == "__main__":
    unittest.main()
