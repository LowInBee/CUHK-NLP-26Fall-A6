from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from time import monotonic
from typing import Any

from .aggregation import choose_verifier_candidate, majority_vote
from .budget import BudgetState, calculate_cost, money
from .client import ClientError, build_client
from .config import Config, load_config, load_price_snapshot
from .datasets import load_questions, sha256_file
from .logging_io import (
    append_call,
    append_event,
    atomic_write_json,
    read_jsonl,
    read_status,
    utc_now,
    write_manifest,
    write_status,
    write_trials_csv,
)
from .parsing import parse_answer
from .prompts import TEMPLATES, prompt_hash
from .schemas import CallRecord, ParsedAnswer, TrialResult
from .scoring import math_evaluator_version, score_answer
from .stats import build_metrics
from .strategies import Candidate, StrategyResult, execute_strategy


class BudgetPaused(RuntimeError):
    pass


def _trial_id(question_id: str, method: str, repetition: int) -> str:
    return f"{question_id}__{method}__r{repetition}"


def _state_path(run_dir: Path) -> Path:
    return run_dir / "trials_state.json"


def _save_trials(run_dir: Path, trials: list[dict[str, Any]]) -> None:
    atomic_write_json(_state_path(run_dir), {"trials": trials})


def _load_trials(run_dir: Path) -> list[dict[str, Any]]:
    path = _state_path(run_dir)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("trials", [])


def _status(run_id: str, total_trials: int) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "status": "created",
        "completed_trials": 0,
        "total_trials": total_trials,
        "total_cost_cny": "0",
        "unknown_cost_cny": "0",
        "unknown_cost_resolved": True,
        "last_completed_trial_id": None,
        "active_calls": [],
        "last_error": None,
        "updated_at_utc": utc_now(),
    }


def _trial_plan(config: Config, questions: list) -> list[dict[str, Any]]:
    return [
        TrialResult(
            run_id="",
            trial_id=_trial_id(question.question_id, method, repetition),
            dataset=question.dataset,
            question_id=question.question_id,
            method=method,
            repetition=repetition,
        ).to_dict()
        for question in questions
        for repetition in range(1, int(config.run["repetitions"]) + 1)
        for method in config.run["conditions"]
    ]


def _manifest(config: Config, run_id: str, questions: list, price: Any, total_trials: int) -> dict[str, Any]:
    dataset_files = {}
    for path in (config.question_file, config.answer_file, config.price_snapshot_path):
        if path.exists():
            dataset_files[str(path.relative_to(config.root))] = sha256_file(path)
    prompt_versions = {
        version: prompt_hash(template)
        for version, template in TEMPLATES.items()
    }
    return {
        "run_id": run_id,
        "created_at_utc": utc_now(),
        "git_commit_or_null": None,
        "source_config_path": str(config.source_path),
        "dataset_files_and_sha256": dataset_files,
        "question_ids": [question.question_id for question in questions],
        "prompt_versions_and_sha256": prompt_versions,
        "model_parameters": {
            "model": config.api["model"],
            "base_url": config.api["base_url"],
            "top_p": config.api["top_p"],
            "reasoning_effort": config.api.get("reasoning_effort", {}),
            "timeout_seconds": config.api["timeout_seconds"],
        },
        "price_snapshot": asdict(price) | {
            key: str(value)
            for key, value in asdict(price).items()
            if isinstance(value, Decimal)
        },
        "scoring_definition": config.scoring,
        "math_evaluator_version": math_evaluator_version()
        if config.scoring.get("math_evaluator")
        else None,
        "bootstrap_definition": {"clusters": "question_id", "repetitions": 10000, "seed": 20261112},
        "conditions": config.run["conditions"],
        "repetitions": config.run["repetitions"],
        "concurrency": config.run["max_concurrency"],
        "code_version": "0.1.0",
        "effective_config_without_secrets": config.effective_without_secrets(),
        "config_sha256": config.config_sha256(),
        "status": "created",
        "completed_trials": 0,
        "total_trials": total_trials,
        "total_cost_cny": "0",
        "unknown_cost_cny": "0",
        "unknown_cost_resolved": True,
    }


def _write_manifest_state(run_dir: Path, manifest: dict[str, Any], status: dict[str, Any]) -> None:
    manifest = dict(manifest)
    for field in ("status", "completed_trials", "total_trials", "total_cost_cny", "unknown_cost_cny", "unknown_cost_resolved"):
        manifest[field] = status.get(field, manifest.get(field))
    write_manifest(run_dir, manifest)


def _update_status(run_dir: Path, status: dict[str, Any], budget: BudgetState, trials: list[dict[str, Any]]) -> None:
    status["completed_trials"] = sum(1 for trial in trials if trial["trial_status"] in {"completed", "failed"})
    status["total_cost_cny"] = money(budget.confirmed_cny)
    status["unknown_cost_cny"] = money(budget.unknown_cny)
    status["unknown_cost_resolved"] = budget.unknown_cny == 0 and not any(
        item.get("state") == "unknown_outcome" for item in status.get("active_calls", [])
    )
    write_status(run_dir, status)


def _run_trials(
    config: Config,
    run_dir: Path,
    run_id: str,
    manifest: dict[str, Any],
    trials: list[dict[str, Any]],
    resume: bool,
    confirm_budget: bool = False,
) -> None:
    questions = {question.question_id: question for question in load_questions(config)}
    price = load_price_snapshot(config)
    status = read_status(run_dir)
    calls = read_jsonl(run_dir / "api_calls.jsonl")
    confirmed = sum((Decimal(str(call.get("total_cost_cny", "0"))) for call in calls if call.get("error_type") is None), Decimal("0"))
    events = read_jsonl(run_dir / "run_events.jsonl")
    confirmed += sum((Decimal(str(event.get("resolved_cost_cny", "0"))) for event in events), Decimal("0"))
    unknown = Decimal(str(status.get("unknown_cost_cny", "0")))
    budget = BudgetState(
        Decimal(str(config.budget["hard_limit_cny"])),
        Decimal(str(config.budget["pause_at_cny"])),
        Decimal(str(config.budget["no_new_batch_at_cny"])),
        confirmed,
        unknown,
        confirm_budget,
    )
    if status.get("active_calls"):
        for active in status["active_calls"]:
            active["state"] = "unknown_outcome"
        status["status"] = "paused_unknown_outcome"
        status["unknown_cost_resolved"] = False
        write_status(run_dir, status)
        _write_manifest_state(run_dir, manifest, status)
        return
    client = build_client(config)

    for trial in trials:
        if trial["trial_status"] in {"completed", "failed"}:
            continue
        if not budget.can_start_request():
            status["status"] = budget.state()
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)
            break
        question = questions[trial["question_id"]]
        candidate_pool = None
        if trial["method"] in {"outcome_verifier", "step_verifier"}:
            candidate_pool = []
            for call in read_jsonl(run_dir / "api_calls.jsonl"):
                if (
                    call.get("question_id") == question.question_id
                    and call.get("repetition") == trial["repetition"]
                    and call.get("method") == "self_consistency_3"
                    and call.get("role") == "solver"
                    and not call.get("error_type")
                ):
                    parsed = parse_answer(
                        call.get("visible_response_text", ""),
                        question.answer_type,
                        call.get("finish_reason"),
                    )
                    candidate_pool.append(
                        Candidate(
                            candidate_id=str(call.get("candidate_id")),
                            text=str(call.get("visible_response_text", "")),
                            raw_answer=parsed.raw_answer,
                            normalized_answer=parsed.normalized_answer,
                            parse_status=parsed.parse_status,
                            call_id=str(call["call_id"]),
                            input_tokens=int(call.get("input_tokens", 0)),
                            output_tokens=int(call.get("output_tokens", 0)),
                            total_cost_cny=str(call.get("total_cost_cny", "0")),
                        )
                    )
            candidate_pool = sorted(candidate_pool, key=lambda item: item.candidate_id)
            if len(candidate_pool) != 3:
                candidate_pool = None
        trial["trial_status"] = "running"
        _save_trials(run_dir, trials)
        status["status"] = "running"
        _update_status(run_dir, status, budget, trials)

        def invoke(prompt: str, role: str, candidate_id: str | None, effort: str, prompt_version: str, prompt_sha: str) -> dict[str, Any]:
            nonlocal status, budget
            existing = next(
                (
                    call
                    for call in read_jsonl(run_dir / "api_calls.jsonl")
                    if call.get("trial_id") == trial["trial_id"]
                    and call.get("role") == role
                    and call.get("candidate_id") == candidate_id
                    and call.get("prompt_sha256") == prompt_sha
                    and not call.get("error_type")
                ),
                None,
            )
            if existing:
                parsed_existing = (
                    parse_answer(existing.get("visible_response_text", ""), question.answer_type, existing.get("finish_reason"))
                    if role == "solver"
                    else None
                )
                return {
                    "call_id": existing["call_id"],
                    "text": existing.get("visible_response_text", ""),
                    "raw_answer": parsed_existing.raw_answer if parsed_existing else "",
                    "normalized_answer": parsed_existing.normalized_answer if parsed_existing else None,
                    "parse_status": parsed_existing.parse_status if parsed_existing else "not_applicable",
                    "input_tokens": int(existing.get("input_tokens", 0)),
                    "output_tokens": int(existing.get("output_tokens", 0)),
                    "total_cost_cny": str(existing.get("total_cost_cny", "0")),
                }
            if not budget.can_start_request():
                raise BudgetPaused("Budget threshold reached before new request")
            prior_unknown = next(
                (
                    call
                    for call in read_jsonl(run_dir / "api_calls.jsonl")
                    if call.get("trial_id") == trial["trial_id"]
                    and call.get("role") == role
                    and call.get("candidate_id") == candidate_id
                    and call.get("error_type") == "unknown_outcome"
                ),
                None,
            )
            retry_of = prior_unknown.get("call_id") if prior_unknown else None
            first_attempt = 1 if prior_unknown else 0
            last_error: ClientError | None = None
            attempt_limit = first_attempt + (2 if config.run.get("retry_transport_once", False) and not prior_unknown else 1)
            for attempt in range(first_attempt, attempt_limit):
                call_id = f"call-{uuid.uuid4().hex}"
                started_at = utc_now()
                started = monotonic()
                status["active_calls"].append(
                    {
                        "call_id": call_id,
                        "trial_id": trial["trial_id"],
                        "candidate_id": candidate_id,
                        "started_at_utc": started_at,
                        "state": "requesting",
                    }
                )
                write_status(run_dir, status)
                try:
                    response = client.complete(
                        prompt=prompt,
                        question_id=question.question_id,
                        role=role,
                        candidate_id=candidate_id or "verifier",
                        repetition=trial["repetition"],
                        reasoning_effort=effort,
                    )
                    input_cost, output_cost, total_cost = calculate_cost(response.usage, price)
                    record = CallRecord(
                        run_id=run_id,
                        call_id=call_id,
                        trial_id=trial["trial_id"],
                        dataset=question.dataset,
                        question_id=question.question_id,
                        method=trial["method"],
                        repetition=trial["repetition"],
                        candidate_id=candidate_id,
                        role=role,
                        started_at_utc=started_at,
                        ended_at_utc=utc_now(),
                        latency_ms=(monotonic() - started) * 1000,
                        transport=client.transport,
                        attempt_index=attempt,
                        retry_of_call_id=retry_of,
                        request_id=response.request_id,
                        response_id=response.response_id,
                        http_status=response.http_status,
                        finish_reason=response.finish_reason,
                        request_model=config.api["model"],
                        response_model=response.model,
                        system_fingerprint=response.system_fingerprint,
                        reasoning_effort=effort,
                        top_p=1.0,
                        prompt_version=prompt_version,
                        prompt_sha256=prompt_sha,
                        input_tokens=int(response.usage.get("prompt_tokens", response.usage.get("input_tokens", 0)) or 0),
                        output_tokens=int(response.usage.get("completion_tokens", response.usage.get("output_tokens", 0)) or 0),
                    cached_input_tokens=int(
                        response.usage.get(
                            "cached_input_tokens",
                            (response.usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                        )
                        or 0
                    ),
                        reasoning_tokens=response.reasoning_tokens,
                        usage_raw=response.usage,
                        price_snapshot_id=price.snapshot_id,
                        input_cost_cny=money(input_cost),
                        output_cost_cny=money(output_cost),
                        total_cost_cny=money(total_cost),
                        visible_response_text=response.visible_text,
                        reasoning_content_saved=response.reasoning_tokens,
                    )
                    append_call(run_dir, record)
                    budget.add_confirmed(total_cost)
                    status["active_calls"] = [item for item in status["active_calls"] if item["call_id"] != call_id]
                    _update_status(run_dir, status, budget, trials)
                    parsed = parse_answer(response.visible_text, question.answer_type, response.finish_reason) if role == "solver" else None
                    return {
                        "call_id": call_id,
                        "text": response.visible_text,
                        "raw_answer": parsed.raw_answer if parsed else "",
                        "normalized_answer": parsed.normalized_answer if parsed else None,
                        "parse_status": parsed.parse_status if parsed else "not_applicable",
                        "input_tokens": record.input_tokens,
                        "output_tokens": record.output_tokens,
                        "total_cost_cny": record.total_cost_cny,
                    }
                except ClientError as exc:
                    last_error = exc
                    record = CallRecord(
                        run_id=run_id,
                        call_id=call_id,
                        trial_id=trial["trial_id"],
                        dataset=question.dataset,
                        question_id=question.question_id,
                        method=trial["method"],
                        repetition=trial["repetition"],
                        candidate_id=candidate_id,
                        role=role,
                        started_at_utc=started_at,
                        ended_at_utc=utc_now(),
                        latency_ms=(monotonic() - started) * 1000,
                        transport=client.transport,
                        attempt_index=attempt,
                        retry_of_call_id=retry_of,
                        http_status=exc.http_status,
                        request_model=config.api["model"],
                        reasoning_effort=effort,
                        top_p=1.0,
                        prompt_version=prompt_version,
                        prompt_sha256=prompt_sha,
                        error_type="unknown_outcome" if exc.unknown_outcome else "client_error",
                        error_message=str(exc),
                        reasoning_content_saved=False,
                    )
                    append_call(run_dir, record)
                    if exc.unknown_outcome:
                        status["active_calls"][-1]["state"] = "unknown_outcome"
                        status["status"] = "paused_unknown_outcome"
                        status["unknown_cost_resolved"] = False
                        _update_status(run_dir, status, budget, trials)
                        raise
                    status["active_calls"] = [item for item in status["active_calls"] if item["call_id"] != call_id]
                    _update_status(run_dir, status, budget, trials)
                    if not (exc.retryable and attempt == 0):
                        raise
                    retry_of = call_id
            raise last_error or ClientError("request failed")

        try:
            result: StrategyResult = execute_strategy(
                question,
                trial["method"],
                int(trial["repetition"]),
                invoke,
                config.api["reasoning_effort"],
                candidate_pool,
            )
            call_index = {call["call_id"]: call for call in read_jsonl(run_dir / "api_calls.jsonl")}
            measured_latency_ms = sum(float(call_index[call_id].get("latency_ms", 0)) for call_id in result.call_ids if call_id in call_index)
            trial.update(
                {
                    "candidate_ids": result.candidate_ids,
                    "selected_candidate_id": result.selected_candidate_id,
                    "candidate_answers": result.candidate_answers,
                    "selected_answer_raw": result.selected_answer_raw,
                    "selected_answer_normalized": result.selected_answer_normalized,
                    "trial_status": "completed",
                    "parse_status": result.parse_status,
                    "is_correct": score_answer(
                        question,
                        ParsedAnswer(
                            result.selected_answer_raw,
                            result.selected_answer_normalized,
                            result.parse_status,
                        ),
                    ),
                    "call_ids": result.call_ids,
                    "end_to_end_latency_ms": measured_latency_ms or result.latency_ms,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "total_cost_cny": money(Decimal(result.total_cost_cny)),
                    "failure_category": result.failure_category,
                }
            )
            status["last_completed_trial_id"] = trial["trial_id"]
            status["last_error"] = None
        except BudgetPaused as exc:
            trial["trial_status"] = "pending"
            status["status"] = budget.state()
            status["last_error"] = str(exc)
            _save_trials(run_dir, trials)
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)
            break
        except KeyboardInterrupt:
            active_unknown = any(item.get("state") == "unknown_outcome" for item in status["active_calls"])
            trial["trial_status"] = "unknown_outcome" if active_unknown else "pending"
            status["status"] = "paused_unknown_outcome" if active_unknown else "interrupted"
            status["unknown_cost_resolved"] = not active_unknown
            status["last_error"] = "Interrupted by operator"
            append_event(run_dir, "interrupted", trial_id=trial["trial_id"], operator_decision="keyboard_interrupt")
            _save_trials(run_dir, trials)
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)
            break
        except ClientError as exc:
            trial["trial_status"] = "unknown_outcome" if exc.unknown_outcome else "failed"
            trial["failure_category"] = "unknown_outcome" if exc.unknown_outcome else "client_error"
            status["last_error"] = str(exc)
            status["status"] = "paused_unknown_outcome" if exc.unknown_outcome else "running"
            _save_trials(run_dir, trials)
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)
            if exc.unknown_outcome:
                break
        finally:
            _save_trials(run_dir, trials)
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)

    if all(trial["trial_status"] in {"completed", "failed"} for trial in trials):
        status["status"] = "completed"
    _update_status(run_dir, status, budget, trials)
    _write_manifest_state(run_dir, manifest, status)
    write_trials_csv(run_dir, trials)
    if status["status"] == "completed":
        build_metrics(run_dir)


def run_new(config_path: str | Path, run_id: str) -> Path:
    config = load_config(config_path)
    questions = load_questions(config)
    price = load_price_snapshot(config)
    run_dir = config.output_root / run_id
    if run_dir.exists():
        raise FileExistsError(f"Run directory already exists: {run_dir}")
    run_dir.mkdir(parents=True)
    (run_dir / "run_events.jsonl").touch()
    trials = _trial_plan(config, questions)
    for trial in trials:
        trial["run_id"] = run_id
    manifest = _manifest(config, run_id, questions, price, len(trials))
    status = _status(run_id, len(trials))
    write_manifest(run_dir, manifest)
    write_status(run_dir, status)
    _save_trials(run_dir, trials)
    _run_trials(config, run_dir, run_id, manifest, trials, resume=False)
    if read_status(run_dir)["status"] == "completed":
        from .plots import plot_metrics

        plot_metrics(run_dir)
    return run_dir


def resume_run(run_dir: str | Path, confirm_budget: bool = False) -> Path:
    run_dir = Path(run_dir).resolve()
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    config = load_config(manifest["source_config_path"])
    if config.config_sha256() != manifest["config_sha256"]:
        raise ValueError("Config hash differs from the manifest; resume requires the original config")
    status = read_status(run_dir)
    if status["status"] == "paused_budget" and not confirm_budget:
        raise RuntimeError("Run is paused at a budget threshold; use --confirm-budget")
    total_cost = Decimal(status.get("total_cost_cny", "0"))
    if total_cost >= Decimal(str(config.budget["no_new_batch_at_cny"])):
        raise RuntimeError("Run reached the no-new-batch budget threshold")
    if confirm_budget:
        if (
            status["status"] != "paused_budget"
            or total_cost < Decimal(str(config.budget["pause_at_cny"]))
            or total_cost >= Decimal(str(config.budget["no_new_batch_at_cny"]))
        ):
            raise RuntimeError("--confirm-budget is only valid for a run paused between the configured 80/90 CNY thresholds")
        append_event(run_dir, "budget_confirmation", operator_decision="confirm-budget")
    trials = _load_trials(run_dir)
    _run_trials(config, run_dir, manifest["run_id"], manifest, trials, resume=True, confirm_budget=confirm_budget)
    if read_status(run_dir)["status"] == "completed":
        from .plots import plot_metrics

        plot_metrics(run_dir)
    return run_dir


def score_run(run_dir: str | Path) -> dict[str, Any]:
    run_dir = Path(run_dir).resolve()
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    config = load_config(manifest["source_config_path"])
    for relative, expected_hash in manifest["dataset_files_and_sha256"].items():
        path = config.root / relative
        if not path.exists() or sha256_file(path) != expected_hash:
            raise ValueError(f"Frozen input hash mismatch: {relative}")
    questions = {question.question_id: question for question in load_questions(config)}
    calls = read_jsonl(run_dir / "api_calls.jsonl")
    events = read_jsonl(run_dir / "run_events.jsonl")
    templates = _load_trials(run_dir)
    calls_by_trial: dict[str, list[dict[str, Any]]] = {}
    for call in calls:
        calls_by_trial.setdefault(call["trial_id"], []).append(call)
    skipped = {
        event.get("trial_id")
        for event in events
        if event.get("event_type") == "unknown_outcome_resolved" and event.get("operator_decision") == "skip"
    }
    resolved_costs: dict[str, Decimal] = {}
    for event in events:
        if event.get("event_type") == "unknown_outcome_resolved" and event.get("trial_id"):
            resolved_costs[event["trial_id"]] = resolved_costs.get(event["trial_id"], Decimal("0")) + Decimal(
                str(event.get("resolved_cost_cny", "0"))
            )
    trials: list[dict[str, Any]] = []
    for template in templates:
        trial = dict(template)
        question = questions[trial["question_id"]]
        own_calls = calls_by_trial.get(trial["trial_id"], [])
        successful = [call for call in own_calls if not call.get("error_type")]
        solver_calls = [call for call in successful if call.get("role") == "solver"]
        verifier_calls = [call for call in successful if call.get("role") == "verifier"]
        if trial["method"] in {"outcome_verifier", "step_verifier"}:
            pool_calls = [
                call
                for call in calls
                if call.get("question_id") == question.question_id
                and call.get("repetition") == trial["repetition"]
                and call.get("method") == "self_consistency_3"
                and call.get("role") == "solver"
                and not call.get("error_type")
            ]
            if len(pool_calls) != 3:
                pool_calls = solver_calls
        else:
            pool_calls = solver_calls
        pool_calls.sort(key=lambda call: str(call.get("candidate_id", "")))
        parsed_candidates = []
        candidate_answers: dict[str, str | None] = {}
        for call in pool_calls:
            parsed = parse_answer(
                call.get("visible_response_text", ""),
                question.answer_type,
                call.get("finish_reason"),
            )
            candidate_id = str(call.get("candidate_id") or "")
            candidate_answers[candidate_id] = parsed.normalized_answer
            parsed_candidates.append(
                {
                    "candidate_id": candidate_id,
                    "raw_answer": parsed.raw_answer,
                    "normalized_answer": parsed.normalized_answer,
                }
            )
        failure = None
        selected_id = None
        selected_answer = None
        if trial["method"] in {"direct_low", "direct_high"} and parsed_candidates:
            selected_id = parsed_candidates[0]["candidate_id"]
            selected_answer = parsed_candidates[0]["normalized_answer"]
        elif trial["method"] == "self_consistency_3" and len(parsed_candidates) == 3:
            selected_id, selected_answer, failure = majority_vote(parsed_candidates)
        elif trial["method"] in {"outcome_verifier", "step_verifier"} and len(parsed_candidates) == 3 and verifier_calls:
            selected_id, failure = choose_verifier_candidate(
                verifier_calls[-1].get("visible_response_text", ""),
                parsed_candidates,
            )
            selected_answer = next(
                (candidate["normalized_answer"] for candidate in parsed_candidates if candidate["candidate_id"] == selected_id),
                None,
            )
        selected = next((candidate for candidate in parsed_candidates if candidate["candidate_id"] == selected_id), None)
        selected_raw = selected["raw_answer"] if selected else ""
        parse_status = "valid" if selected and selected_answer is not None else "invalid"
        used_calls = list(pool_calls)
        if trial["method"] in {"direct_low", "direct_high"}:
            used_calls = pool_calls[:1]
        if trial["method"] in {"outcome_verifier", "step_verifier"}:
            used_calls += verifier_calls[-1:]
        expected_calls = 1 if trial["method"] in {"direct_low", "direct_high"} else 3
        complete = len(pool_calls) >= expected_calls and (
            trial["method"] not in {"outcome_verifier", "step_verifier"} or bool(verifier_calls)
        )
        unresolved = any(call.get("error_type") == "unknown_outcome" for call in own_calls) and not complete
        if trial["trial_id"] in skipped:
            trial_status = "failed"
            failure = "unknown_outcome_resolved_skip"
        elif unresolved:
            trial_status = "unknown_outcome"
            failure = "unknown_outcome"
        elif complete:
            trial_status = "completed"
        elif any(call.get("error_type") for call in own_calls):
            trial_status = "failed"
            failure = failure or "client_error"
        else:
            trial_status = "pending"
        trial.update(
            {
                "candidate_ids": [candidate["candidate_id"] for candidate in parsed_candidates],
                "selected_candidate_id": selected_id,
                "candidate_answers": candidate_answers,
                "selected_answer_raw": selected_raw,
                "selected_answer_normalized": selected_answer,
                "trial_status": trial_status,
                "parse_status": parse_status,
                "is_correct": score_answer(
                    question,
                    ParsedAnswer(selected_raw, selected_answer, parse_status),
                ),
                "call_ids": [call["call_id"] for call in used_calls],
                "end_to_end_latency_ms": sum(float(call.get("latency_ms", 0)) for call in used_calls),
                "input_tokens": sum(int(call.get("input_tokens", 0)) for call in used_calls),
                "output_tokens": sum(int(call.get("output_tokens", 0)) for call in used_calls),
                "total_cost_cny": money(
                    sum((Decimal(str(call.get("total_cost_cny", "0"))) for call in used_calls), Decimal("0"))
                    + resolved_costs.get(trial["trial_id"], Decimal("0"))
                ),
                "failure_category": failure or ("parse_failure" if parse_status != "valid" else None),
            }
        )
        trials.append(trial)
    _save_trials(run_dir, trials)
    write_trials_csv(run_dir, trials)
    return build_metrics(run_dir)


def plot_run(run_dir: str | Path) -> list[Path]:
    from .plots import plot_metrics

    return plot_metrics(Path(run_dir).resolve())


def status_summary(run_dir: str | Path) -> dict[str, Any]:
    return read_status(Path(run_dir).resolve())
