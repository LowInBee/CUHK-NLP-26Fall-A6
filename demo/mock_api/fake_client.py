from __future__ import annotations

import json
import re
import uuid
from typing import Any

from a6_scaling.client import ClientError
from a6_scaling.schemas import ClientResponse


class FakeClient:
    transport = "mock"

    def __init__(self, config):
        self.config = config
        fixture = config.root / "demo" / "fixtures" / "fake_responses.jsonl"
        self.responses: dict[tuple[str, str, str, int], dict[str, Any]] = {}
        if fixture.exists():
            with fixture.open(encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        row = json.loads(line)
                        key = (str(row["question_id"]), str(row.get("role", "solver")), str(row.get("candidate_id", "candidate-1")), int(row.get("repetition", 1)))
                        self.responses[key] = row

    def complete(self, *, prompt: str, question_id: str | None = None, role: str = "solver", candidate_id: str = "candidate-1", repetition: int = 1, **_: Any) -> ClientResponse:
        question_id = question_id or self._question_from_prompt(prompt)
        row = self.responses.get((str(question_id), role, candidate_id, int(repetition))) or self._fallback_row(role)
        if row.get("interrupt"):
            raise KeyboardInterrupt("fixture interruption")
        if row.get("error"):
            raise ClientError(str(row["error"]), http_status=int(row.get("http_status", 400)))
        return ClientResponse(
            visible_text=str(row.get("text", "")),
            finish_reason=row.get("finish_reason", "stop"),
            usage=dict(row.get("usage", {"prompt_tokens": 1, "completion_tokens": 1})),
            request_id=row.get("request_id", f"mock-req-{uuid.uuid4().hex[:12]}"),
            response_id=row.get("response_id", f"mock-resp-{uuid.uuid4().hex[:12]}"),
            model=self.config.api["model"],
            system_fingerprint="mock",
            reasoning_tokens=int(row.get("reasoning_tokens", 0)),
            reasoning_content=None,
            http_status=200,
        )

    @staticmethod
    def _question_from_prompt(prompt: str) -> str:
        match = re.search(r"\b(q\d+|pilot-q\d+|dev-q\d+)\b", prompt, re.I)
        return match.group(1) if match else "unknown"

    @staticmethod
    def _fallback_row(role: str) -> dict[str, Any]:
        if role == "verifier":
            return {"text": "SELECTED_CANDIDATE: candidate-1\nCONFIDENCE: 0.5\nCRITERION: deterministic mock"}
        return {"text": "FINAL_ANSWER: 0", "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
