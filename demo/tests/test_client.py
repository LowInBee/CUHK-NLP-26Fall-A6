import unittest
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from a6_scaling.client import ClientError, DeepSeekClient


class ApiError(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class ClientTests(unittest.TestCase):
    def test_mock_run_needs_neither_a_key_nor_network(self):
        from a6_scaling.runner import run_new

        root = Path(__file__).resolve().parents[2]
        with patch("a6_scaling.client.api_key_required", side_effect=AssertionError("Mock requested a key")), patch(
            "socket.socket.connect", side_effect=AssertionError("Mock attempted network access")
        ):
            run_dir = run_new(root / "configs" / "dev.toml", f"unittest-offline-{uuid.uuid4().hex[:8]}")
        status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["status"], "completed")

    def test_authentication_failure_stops_further_requests(self):
        from a6_scaling.runner import run_new

        root = Path(__file__).resolve().parents[2]
        client = SimpleNamespace(transport="mock", complete=Mock(side_effect=ClientError("Unauthorized", http_status=401)))
        with patch("a6_scaling.runner.build_client", return_value=client):
            run_dir = run_new(root / "configs" / "dev.toml", f"unittest-auth-{uuid.uuid4().hex[:8]}")
        status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["status"], "failed")
        self.assertEqual(client.complete.call_count, 1)
        self.assertEqual(status["active_calls"], [])

    def make_client(self, error):
        client = object.__new__(DeepSeekClient)
        client.config = SimpleNamespace(api={"model": "deepseek-flash"})
        create = Mock(side_effect=error)
        client._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )
        return client

    def test_explicit_rejections_are_not_retried_or_unknown(self):
        for status in (400, 401, 403, 404, 413, 422):
            with self.subTest(status=status):
                with self.assertRaises(ClientError) as raised:
                    self.make_client(ApiError(status)).complete(prompt="test", reasoning_effort="low")
                self.assertFalse(raised.exception.retryable)
                self.assertFalse(raised.exception.unknown_outcome)

    def test_sdk_retries_are_disabled_and_output_is_not_capped(self):
        config = SimpleNamespace(
            api={"base_url": "https://api.deepseek.com", "timeout_seconds": 180, "model": "deepseek-flash"}
        )
        with patch("a6_scaling.client.api_key_required", return_value="test-credential"), patch("openai.OpenAI") as sdk:
            client = DeepSeekClient(config)
            self.assertEqual(sdk.call_args.kwargs["max_retries"], 0)
            response = SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="FINAL_ANSWER: 42"), finish_reason="stop")],
                usage={"prompt_tokens": 1, "completion_tokens": 1},
            )
            sdk.return_value.chat.completions.create.return_value = response
            client.complete(prompt="test", reasoning_effort="low")
            request = sdk.return_value.chat.completions.create.call_args.kwargs
            self.assertNotIn("max_tokens", request)
            self.assertEqual(request["extra_body"], {"thinking": {"type": "enabled"}})

    def test_seed_temperature_and_sample_count_reach_sdk(self):
        client = self.make_client(None)
        client.config.api.update(seed_supported=True, temperature_supported=True, temperature=0.65, top_p=0.9)
        create = client._client.chat.completions.create
        create.side_effect = None
        create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="FINAL_ANSWER: 42"), finish_reason="stop")],
            usage={"prompt_tokens": 1, "completion_tokens": 1},
        )
        client.complete(prompt="test", reasoning_effort="high", seed=29)
        request = create.call_args.kwargs
        self.assertEqual(request["seed"], 29)
        self.assertEqual(request["temperature"], 0.65)
        self.assertEqual(request["top_p"], 0.9)
        self.assertEqual(request["n"], 1)

    def test_unsupported_seed_is_not_silently_ignored(self):
        client = self.make_client(None)
        with self.assertRaisesRegex(ValueError, "Seeded sampling"):
            client.complete(prompt="test", reasoning_effort="high", seed=29)
        client._client.chat.completions.create.assert_not_called()

    def test_server_error_remains_unknown_and_non_retryable(self):
        with self.assertRaises(ClientError) as raised:
            self.make_client(ApiError(503)).complete(prompt="test", reasoning_effort="low")
        self.assertFalse(raised.exception.retryable)
        self.assertTrue(raised.exception.unknown_outcome)


if __name__ == "__main__":
    unittest.main()
