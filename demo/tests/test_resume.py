import json
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from a6_scaling.runner import _method_latency_ms, resume_run, run_new, score_run
from a6_scaling.strategies import execute_strategy


class ResumeTests(unittest.TestCase):
    def test_response_logged_before_status_clear_is_not_unknown(self):
        root = Path(__file__).resolve().parents[2]
        run_dir = run_new(root / "configs" / "dev.toml", f"unittest-clear-{uuid.uuid4().hex[:8]}")
        calls = [json.loads(line) for line in (run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()]
        status_path = run_dir / "status.json"
        status = json.loads(status_path.read_text(encoding="utf-8"))
        status["active_calls"] = [{
            "call_id": calls[0]["call_id"], "trial_id": calls[0]["trial_id"],
            "candidate_id": calls[0]["candidate_id"],
            "started_at_utc": calls[0]["started_at_utc"], "state": "requesting",
        }]
        status_path.write_text(json.dumps(status), encoding="utf-8")
        resume_run(run_dir)
        restored = json.loads(status_path.read_text(encoding="utf-8"))
        self.assertEqual(restored["status"], "completed")
        self.assertEqual(restored["active_calls"], [])
        self.assertEqual(len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()), 34)

    def test_concurrent_latency_is_not_the_sum_of_request_durations(self):
        calls = [
            {"role": "solver", "started_at_utc": "2026-11-14T00:00:00Z", "latency_ms": 1000},
            {"role": "solver", "started_at_utc": "2026-11-14T00:00:00.100Z", "latency_ms": 2000},
            {"role": "verifier", "latency_ms": 500},
        ]
        self.assertAlmostEqual(_method_latency_ms(calls), 2600, places=3)

    def test_resume_only_runs_the_unfinished_trials(self):
        root = Path(__file__).resolve().parents[2]
        run_id = f"unittest-partial-{uuid.uuid4().hex[:8]}"
        invocations = 0

        def interrupt(*args, **kwargs):
            nonlocal invocations
            invocations += 1
            if invocations == 3:
                raise KeyboardInterrupt
            return execute_strategy(*args, **kwargs)

        with patch("a6_scaling.runner.execute_strategy", side_effect=interrupt):
            run_dir = run_new(root / "configs" / "dev.toml", run_id)
        first = (run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(first), 2)
        with patch("a6_scaling.runner.load_config", side_effect=AssertionError("Must use frozen manifest")):
            resume_run(run_dir)
        second = (run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(second), 34)
        self.assertEqual(second[:2], first)
        self.assertTrue((run_dir / "summary.csv").exists())

    def test_resume_does_not_duplicate_completed_calls(self):
        root = Path(__file__).resolve().parents[2]
        run_id = f"unittest-resume-{uuid.uuid4().hex[:8]}"
        run_dir = root / "demo" / ".tmp" / "runs" / run_id
        run_new(root / "configs" / "dev.toml", run_id)
        first_calls = len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines())
        resume_run(run_dir)
        second_calls = len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines())
        self.assertEqual(first_calls, 34)
        self.assertEqual(second_calls, first_calls)
        status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["status"], "completed")
        metrics = score_run(run_dir)
        self.assertTrue(all(value["accuracy"] == 1 for value in metrics["methods"].values()))
        self.assertEqual(len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()), 34)


if __name__ == "__main__":
    unittest.main()
