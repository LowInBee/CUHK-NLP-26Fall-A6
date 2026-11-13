import json
import unittest
import uuid
from pathlib import Path

from a6_scaling.runner import resume_run, run_new, score_run


class ResumeTests(unittest.TestCase):
    def test_resume_does_not_duplicate_completed_calls(self):
        root = Path(__file__).resolve().parents[2]
        run_id = f"unittest-resume-{uuid.uuid4().hex[:8]}"
        run_dir = root / "demo" / ".tmp" / "runs" / run_id
        run_new(root / "configs" / "dev.toml", run_id)
        first_calls = len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines())
        resume_run(run_dir)
        second_calls = len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines())
        self.assertEqual(first_calls, 14)
        self.assertEqual(second_calls, first_calls)
        status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["status"], "completed")
        metrics = score_run(run_dir)
        self.assertTrue(all(value["accuracy"] == 1 for value in metrics["methods"].values()))
        self.assertEqual(len((run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()), 14)


if __name__ == "__main__":
    unittest.main()
