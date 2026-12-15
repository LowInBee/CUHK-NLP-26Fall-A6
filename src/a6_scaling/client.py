from __future__ import annotations

import importlib.util
import re
from typing import Any

from .config import Config, api_key_required
from .schemas import ClientResponse


class ClientError(RuntimeError):
    def __init__(self, message: str, *, unknown_outcome: bool = False, retryable: bool = False, http_status: int | None = None):
        super().__init__(message)
        self.unknown_outcome = unknown_outcome
        self.retryable = retryable
        self.http_status = http_status


def _usage_dict(usage: Any) -> dict[str, Any]:
    if usage is None:
        return {}
    if isinstance(usage, dict):
        return dict(usage)
    if hasattr(usage, "model_dump"):
        return usage.model_dump()
    return {key: getattr(usage, key) for key in dir(usage) if not key.startswith("_") and isinstance(getattr(usage, key), (int, float, str, dict))}


def request_parameters(config: Config, reasoning_effort: str, seed: int | None = None) -> dict[str, Any]:
    parameters: dict[str, Any] = {
        "model": config.api["model"],
        "top_p": config.api.get("top_p", 1.0),
        "n": 1,
    }
    if reasoning_effort == "none":
        parameters["extra_body"] = {"thinking": {"type": "disabled"}}
    else:
        parameters["reasoning_effort"] = reasoning_effort
        if config.api.get("thinking_enabled", True):
            parameters["extra_body"] = {"thinking": {"type": "enabled"}}
    if "temperature" in config.api:
        if not config.api.get("temperature_supported", False):
            raise ValueError("Temperature requires an explicitly verified API capability")
        parameters["temperature"] = config.api["temperature"]
    if seed is not None:
        if not config.api.get("seed_supported", False):
            raise ValueError("Seeded sampling requires an explicitly verified API capability")
        parameters["seed"] = seed
    return parameters


class DeepSeekClient:
    transport = "deepseek_http"

    def __init__(self, config: Config):
        api_key = api_key_required(config)
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("Install the openai package for real API mode") from exc
        self.config = config
        self._client = OpenAI(
            api_key=api_key,
            base_url=config.api["base_url"],
            timeout=float(config.api["timeout_seconds"]),
            max_retries=0,
        )

    def complete(self, *, prompt: str, reasoning_effort: str, seed: int | None = None, **_: Any) -> ClientResponse:
        parameters = request_parameters(self.config, reasoning_effort, seed)
        try:
            response = self._client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}],
                **parameters,
            )
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            message = re.sub(r"sk-[A-Za-z0-9_-]+", "[redacted]", str(exc))
            # A sent request has an unknown billing state unless the server explicitly rejected it.
            known_rejection = status in {400, 401, 403, 404, 413, 422}
            raise ClientError(message, unknown_outcome=not known_rejection, retryable=False, http_status=status) from None
        choice = response.choices[0]
        message = choice.message
        usage = _usage_dict(getattr(response, "usage", None))
        details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = int(details.get("reasoning_tokens", 0) or 0)
        return ClientResponse(
            visible_text=getattr(message, "content", "") or "",
            finish_reason=getattr(choice, "finish_reason", None),
            usage=usage,
            request_id=getattr(response, "_request_id", None),
            response_id=getattr(response, "id", None),
            model=getattr(response, "model", self.config.api["model"]),
            system_fingerprint=getattr(response, "system_fingerprint", None),
            reasoning_tokens=reasoning_tokens,
            reasoning_content=None,
            http_status=200,
        )


def build_client(config: Config) -> Any:
    if not config.mock_api:
        return DeepSeekClient(config)
    fake_path = config.root / "demo" / "mock_api" / "fake_client.py"
    spec = importlib.util.spec_from_file_location("a6_demo_fake_client", fake_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load offline fake client: {fake_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.FakeClient(config)

