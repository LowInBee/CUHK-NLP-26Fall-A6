from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from time import monotonic
from typing import Callable

from .aggregation import choose_verifier_candidate, majority_vote
from .prompts import render_solver, render_verifier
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


Invoke = Callable[[str, str, str | None, str, str, str], dict]


def execute_strategy(
    question: Question,
    method: str,
    repetition: int,
    invoke: Invoke,
    reasoning_efforts: dict[str, str],
    candidate_pool: list[Candidate] | None = None,
) -> StrategyResult:
    started = monotonic()
    candidates: list[Candidate] = []

    def generate(candidate_id: str) -> Candidate:
        effort = reasoning_efforts[method]
        version, prompt_sha, prompt = render_solver(
            question.statement,
            effort,
            candidate=method in {"self_consistency_3", "outcome_verifier", "step_verifier"},
        )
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
        candidates.append(candidate)
        return candidate

    if method in {"direct_low", "direct_high"}:
        candidate = generate("candidate-1")
        return _result_from_candidate(candidate, started)

    if method in {"outcome_verifier", "step_verifier"} and candidate_pool:
        candidates.extend(candidate_pool)
    else:
        for index in range(1, 4):
            generate(f"candidate-{index}")

    candidate_dicts = [
        {
            "candidate_id": candidate.candidate_id,
            "text": candidate.text,
            "raw_answer": candidate.raw_answer,
            "normalized_answer": candidate.normalized_answer,
        }
        for candidate in candidates
    ]
    if method == "self_consistency_3":
        selected_id, selected_answer, failure = majority_vote(candidate_dicts)
    else:
        version, prompt_sha, prompt = render_verifier(question.statement, candidate_dicts, method == "step_verifier")
        verifier = invoke(prompt, "verifier", None, reasoning_efforts[method], version, prompt_sha)
        candidate_id, failure = choose_verifier_candidate(verifier["text"], candidate_dicts)
        selected_id = candidate_id
        selected_answer = next(
            (candidate.normalized_answer for candidate in candidates if candidate.candidate_id == selected_id),
            None,
        )
        candidates.append(
            Candidate(
                candidate_id="verifier",
                text=verifier["text"],
                raw_answer="",
                normalized_answer=None,
                parse_status="not_applicable",
                call_id=verifier["call_id"],
                input_tokens=verifier["input_tokens"],
                output_tokens=verifier["output_tokens"],
                total_cost_cny=verifier["total_cost_cny"],
            )
        )
    selected = next((candidate for candidate in candidates if candidate.candidate_id == selected_id), None)
    if selected is None and selected_answer is not None:
        selected = next((candidate for candidate in candidates if candidate.normalized_answer == selected_answer), None)
    return StrategyResult(
        selected_candidate_id=selected_id,
        selected_answer_raw=selected.raw_answer if selected else "",
        selected_answer_normalized=selected_answer,
        parse_status=selected.parse_status if selected else "invalid",
        candidate_ids=[candidate.candidate_id for candidate in candidates if candidate.candidate_id != "verifier"],
        candidate_answers={candidate.candidate_id: candidate.normalized_answer for candidate in candidates if candidate.candidate_id != "verifier"},
        call_ids=[candidate.call_id for candidate in candidates],
        input_tokens=sum(candidate.input_tokens for candidate in candidates),
        output_tokens=sum(candidate.output_tokens for candidate in candidates),
        total_cost_cny=str(sum((Decimal(candidate.total_cost_cny) for candidate in candidates), Decimal("0"))),
        failure_category=failure,
        latency_ms=(monotonic() - started) * 1000,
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
