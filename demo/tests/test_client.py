import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from a6_scaling.client import ClientError, DeepSeekClient


class ApiError(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class ClientTests(unittest.TestCase):
    def make_client(self, error):
        client = object.__new__(DeepSeekClient)
        client.config = SimpleNamespace(api={"model": "deepseek-flash"})
        create = Mock(side_effect=error)
        client._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )
        return client

    def test_explicit_rejections_are_retryable_but_not_unknown(self):
        for status in (400, 401, 403, 404, 413, 422):
            with self.subTest(status=status):
                with self.assertRaises(ClientError) as raised:
                    self.make_client(ApiError(status)).complete(prompt="test", reasoning_effort="low")
                self.assertTrue(raised.exception.retryable)
                self.assertFalse(raised.exception.unknown_outcome)

    def test_server_error_remains_unknown_and_non_retryable(self):
        with self.assertRaises(ClientError) as raised:
            self.make_client(ApiError(503)).complete(prompt="test", reasoning_effort="low")
        self.assertFalse(raised.exception.retryable)
        self.assertTrue(raised.exception.unknown_outcome)


if __name__ == "__main__":
    unittest.main()
