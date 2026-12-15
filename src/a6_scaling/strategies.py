from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal
from time import monotonic
from typing import Callable

from .aggregation import choose_scored_candidate, majority_vote, parse_verifier_score
from .prompts import render_candidate_verifier, render_solver
from .schemas import Question


@dataclass
class Candidate:
    candidate_id: str
    text: str
    raw_answer: str
    normalized_answer: str | None
    parse_status: str
    call_id: str
    input_tokens: int
    output_tokens: int
    total_cost_cny: str


@dataclass
class StrategyResult:
    selected_candidate_id: str | None
    selected_answer_raw: str
    selected_answer_normalized: str | None
    parse_status: str
    candidate_ids: list[str]
    candidate_answers: dict[str, str | None]
    call_ids: list[str]
    input_tokens: int
    output_tokens: int
    total_cost_cny: str
    failure_category: str | None
    latency_ms: float
    candidate_scores: dict[str, float | None] = field(default_factory=dict)
    verifier_details: dict[str, dict] = field(default_factory=dict)


Invoke = Callable[[str, str, str | None, str, str, str], dict]


def execute_strategy(
    question: Question,
    method: str,
    repetition: int,
    invoke: Invoke,
    reasoning_efforts: dict[str, str],
    max_concurrency: int = 1,
    *,
    solver_effort: str | None = None,
    verifier_effort: str | None = None,
    candidate_count: int = 3,
) -> StrategyResult:
    if method not in {"direct_low", "direct_high", "self_consistency_3", "outcome_verifier", "step_verifier"}:
        raise ValueError(f"Unsupported strategy: {method}")
    if type(candidate_count) is not int or candidate_count < 1:
        raise ValueError("candidate_count must be a positive integer")
    if type(max_concurrency) is not int or max_concurrency < 1:
        raise ValueError("max_concurrency must be a positive integer")
    started = monotonic()
    effort = solver_effort if solver_effort is not None else reasoning_efforts[method]

    def generate(candidate_id: str) -> Candidate:
        version, prompt_sha, prompt = render_solver(question.statement)
        result = invoke(prompt, "solver", candidate_id, effort, version, prompt_sha)
        candidate = Candidate(
            candidate_id=candidate_id,
            text=result["text"],
            raw_answer=result["raw_answer"],
            normalized_answer=result["normalized_answer"],
            parse_status=result["parse_status"],
            call_id=result["call_id"],
            input_tokens=result["input_tokens"],
            output_tokens=result["output_tokens"],
            total_cost_cny=result["total_cost_cny"],
        )
        return candidate

    if method in {"direct_low", "direct_high"}:
        candidate = generate("candidate-1")
        return _result_from_candidate(candidate, started)

    with ThreadPoolExecutor(max_workers=min(candidate_count, max_concurrency)) as executor:
        candidates = list(executor.map(generate, [f"candidate-{index}" for index in range(1, candidate_count + 1)]))

    candidate_dicts = [
        {
            "candidate_id": candidate.candidate_id,
            "text": candidate.text,
            "raw_answer": candidate.raw_answer,
            "normalized_answer": candidate.normalized_answer if candidate.parse_status == "valid" else None,
            "parse_status": candidate.parse_status,
        }
        for candidate in candidates
    ]
    candidate_scores: dict[str, float | None] = {}
    verifier_details: dict[str, dict] = {}
    verifier_calls: list[dict] = []
    if method == "self_consistency_3":
        selected_id, selected_answer, failure = majority_vote(candidate_dicts)
    else:
        step = method == "step_verifier"
        scoring_effort = verifier_effort if verifier_effort is not None else reasoning_efforts[method]
        # Verification stays serial so latency is solver wall time plus all verifier calls.
        for candidate in candidate_dicts:
            version, prompt_sha, prompt = render_candidate_verifier(question.statement, candidate, step)
            candidate_id = candidate["candidate_id"]
            verifier = invoke(prompt, "verifier", candidate_id, scoring_effort, version, prompt_sha)
            verifier_calls.append(verifier)
            score, details, _ = parse_verifier_score(verifier["text"], step, verifier.get("finish_reason"))
            candidate_scores[candidate_id] = score
            verifier_details[candidate_id] = details
        selected_id, selected_answer, failure = choose_scored_candidate(candidate_dicts, candidate_scores)
    selected = next((candidate for candidate in candidates if candidate.candidate_id == selected_id), None)
    return StrategyResult(
        selected_candidate_id=selected_id,
        selected_answer_raw=selected.raw_answer if selected else "",
        selected_answer_normalized=selected_answer,
        parse_status=selected.parse_status if selected else "invalid",
        candidate_ids=[candidate.candidate_id for candidate in candidates],
        candidate_answers={candidate["candidate_id"]: candidate["normalized_answer"] for candidate in candidate_dicts},
        call_ids=[candidate.call_id for candidate in candidates] + [call["call_id"] for call in verifier_calls],
        input_tokens=sum(candidate.input_tokens for candidate in candidates) + sum(call["input_tokens"] for call in verifier_calls),
        output_tokens=sum(candidate.output_tokens for candidate in candidates) + sum(call["output_tokens"] for call in verifier_calls),
        total_cost_cny=str(
            sum((Decimal(candidate.total_cost_cny) for candidate in candidates), Decimal("0"))
            + sum((Decimal(call["total_cost_cny"]) for call in verifier_calls), Decimal("0"))
        ),
        failure_category=failure,
        latency_ms=(monotonic() - started) * 1000,
        candidate_scores=candidate_scores,
        verifier_details=verifier_details,
    )


def _result_from_candidate(candidate: Candidate, started: float) -> StrategyResult:
    return StrategyResult(
        selected_candidate_id=candidate.candidate_id,
        selected_answer_raw=candidate.raw_answer,
        selected_answer_normalized=candidate.normalized_answer,
        parse_status=candidate.parse_status,
        candidate_ids=[candidate.candidate_id],
        candidate_answers={candidate.candidate_id: candidate.normalized_answer},
        call_ids=[candidate.call_id],
        input_tokens=candidate.input_tokens,
        output_tokens=candidate.output_tokens,
        total_cost_cny=candidate.total_cost_cny,
        failure_category=None if candidate.parse_status == "valid" else "parse_failure",
        latency_ms=(monotonic() - started) * 1000,
    )
