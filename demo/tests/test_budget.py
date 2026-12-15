import json
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from a6_scaling.budget import BudgetState, calculate_cost
from a6_scaling.client import ClientError
from a6_scaling.runner import run_new
from a6_scaling.schemas import ClientResponse, PriceSnapshot


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.price = PriceSnapshot(
            "test", "fixture", "2026-11-12T00:00:00Z", "CNY",
            Decimal("2"), Decimal("0.2"), Decimal("8"),
        )

    def test_cached_input_and_output_cost(self):
        input_cost, output_cost, total = calculate_cost(
            {"prompt_tokens": 1000000, "completion_tokens": 1000000, "cached_input_tokens": 100000},
            self.price,
        )
        self.assertEqual(input_cost, Decimal("1.82"))
        self.assertEqual(output_cost, Decimal("8"))
        self.assertEqual(total, Decimal("9.82"))

    def test_budget_pause_and_hard_limits(self):
        budget = BudgetState(Decimal(100), Decimal(80), Decimal(90), Decimal("79.99"))
        self.assertTrue(budget.can_start_request())
        budget.add_confirmed(Decimal("0.01"))
        self.assertEqual(budget.state(), "paused_budget")
        self.assertFalse(budget.can_start_request())
        budget.budget_confirmed = True
        self.assertTrue(budget.can_start_request())
        budget.add_confirmed(Decimal(10))
        self.assertFalse(budget.can_start_request())
        budget.add_confirmed(Decimal(10))
        self.assertEqual(budget.state(), "failed_budget")

    def test_deepseek_cache_usage(self):
        _, _, total = calculate_cost(
            {"prompt_tokens": 1000000, "completion_tokens": 1000000, "prompt_cache_hit_tokens": 100000},
            self.price,
        )
        self.assertEqual(total, Decimal("9.82"))

    def test_safe_rejection_retries_once_with_linked_call(self):
        root = Path(__file__).resolve().parents[2]
        run_id = f"unittest-retry-{uuid.uuid4().hex[:8]}"

        class RetryClient:
            transport = "test"

            def __init__(self):
                self.calls = 0

            def complete(self, *, role, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise ClientError("rejected before execution", retryable=True, http_status=400)
                text = (
                    '{"score": 0.9, "reason": "mock", "steps": [{"index": 1, "score": 0.9, "reason": "mock"}]}'
                    if role == "verifier"
                    else "FINAL_ANSWER: 42"
                )
                return ClientResponse(
                    visible_text=text,
                    finish_reason="stop",
                    usage={"prompt_tokens": 1, "completion_tokens": 1},
                    request_id=f"request-{self.calls}",
                    response_id=f"response-{self.calls}",
                    model="deepseek-flash",
                    system_fingerprint="test",
                )

        client = RetryClient()
        with patch("a6_scaling.runner.build_client", return_value=client):
            run_dir = run_new(root / "configs" / "dev.toml", run_id)

        calls = [json.loads(line) for line in (run_dir / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(calls), 35)
        self.assertEqual(calls[0]["error_type"], "client_error")
        self.assertFalse(calls[0]["retry_of_call_id"])
        self.assertEqual(calls[1]["attempt_index"], 1)
        self.assertEqual(calls[1]["retry_of_call_id"], calls[0]["call_id"])
        self.assertNotEqual(calls[1]["call_id"], calls[0]["call_id"])


if __name__ == "__main__":
    unittest.main()
