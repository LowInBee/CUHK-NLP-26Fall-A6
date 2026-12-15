from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Question:
    dataset: str
    question_id: str
    statement: str
    gold_answer: str
    answer_type: str = "integer"
    source_file_sha256: str = ""


@dataclass
class CallRecord:
    run_id: str
    call_id: str
    trial_id: str
    dataset: str
    question_id: str
    method: str
    repetition: int
    candidate_id: str | None
    role: str
    started_at_utc: str
    ended_at_utc: str
    latency_ms: float
    transport: str
    attempt_index: int = 0
    retry_of_call_id: str | None = None
    request_id: str | None = None
    response_id: str | None = None
    http_status: int | None = None
    finish_reason: str | None = None
    request_model: str = ""
    response_model: str = ""
    system_fingerprint: str | None = None
    reasoning_effort: str | None = None
    top_p: float = 1.0
    seed: int | None = None
    request_seed: int | None = None
    temperature: float | None = None
    sample_count: int = 1
    request_parameters: dict[str, Any] = field(default_factory=dict)
    model_version: str | None = None
    prompt_version: str = ""
    prompt_sha256: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0
    usage_raw: dict[str, Any] = field(default_factory=dict)
    price_snapshot_id: str | None = None
    input_cost_cny: str = "0"
    output_cost_cny: str = "0"
    total_cost_cny: str = "0"
    error_type: str | None = None
    error_message: str | None = None
    visible_response_text: str = ""
    reasoning_content_saved: bool | int = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrialResult:
    run_id: str
    trial_id: str
    dataset: str
    question_id: str
    method: str
    repetition: int
    candidate_ids: list[str] = field(default_factory=list)
    selected_candidate_id: str | None = None
    candidate_answers: dict[str, str | None] = field(default_factory=dict)
    selected_answer_raw: str = ""
    selected_answer_normalized: str | None = None
    trial_status: str = "pending"
    parse_status: str = "invalid"
    is_correct: bool = False
    call_ids: list[str] = field(default_factory=list)
    end_to_end_latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    total_cost_cny: str = "0"
    failure_category: str | None = None
    strategy: str = ""
    solver_effort: str = ""
    verifier_strength: str = "none"
    seed: int | None = None
    candidate_count: int = 1
    candidate_correct: dict[str, bool] = field(default_factory=dict)
    candidate_scores: dict[str, float | None] = field(default_factory=dict)
    verifier_details: dict[str, dict[str, Any]] = field(default_factory=dict)
    reasoning_tokens: int = 0
    total_cost_usd: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PriceSnapshot:
    snapshot_id: str
    source: str
    captured_at_utc: str
    currency: str
    uncached_input_cny_per_million_tokens: Decimal
    cached_input_cny_per_million_tokens: Decimal
    output_cny_per_million_tokens: Decimal


@dataclass(frozen=True)
class ParsedAnswer:
    raw_answer: str
    normalized_answer: str | None
    parse_status: str
    reason: str | None = None


@dataclass(frozen=True)
class ClientResponse:
    visible_text: str
    finish_reason: str | None
    usage: dict[str, Any]
    request_id: str | None
    response_id: str | None
    model: str
    system_fingerprint: str | None
    reasoning_tokens: int = 0
    reasoning_content: str | None = None
    http_status: int | None = 200
