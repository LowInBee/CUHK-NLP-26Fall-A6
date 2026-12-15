from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import uuid
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Any

from .aggregation import choose_scored_candidate, choose_verifier_candidate, majority_vote, parse_verifier_score
from .budget import BudgetState, calculate_cost, money
from .client import ClientError, build_client, request_parameters
from .config import Config, load_config, load_price_snapshot, project_root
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
from .strategies import StrategyResult, execute_strategy


class BudgetPaused(RuntimeError):
    pass


def _method_latency_ms(calls: list[dict[str, Any]]) -> float:
    solvers = [call for call in calls if call.get("role") == "solver"]
    verifiers = [call for call in calls if call.get("role") == "verifier"]
    if len(solvers) > 1:
        starts = [datetime.fromisoformat(call["started_at_utc"].replace("Z", "+00:00")).timestamp() for call in solvers]
        solver_ms = (
            max(start + float(call["latency_ms"]) / 1000 for start, call in zip(starts, solvers)) - min(starts)
        ) * 1000
    else:
        solver_ms = sum(float(call.get("latency_ms", 0)) for call in solvers)
    return solver_ms + sum(float(call.get("latency_ms", 0)) for call in verifiers)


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
    matrix = config.raw.get("matrix")
    strategies = {"none": "self_consistency_3", "outcome": "outcome_verifier", "step": "step_verifier"}
    conditions = [
        (f"{effort}__{strength}", strategies[strength], effort, strength, matrix["candidate_count"])
        for effort in matrix["solver_efforts"]
        for strength in matrix["verifier_strengths"]
    ] if matrix else [
        (method, method, config.api["reasoning_effort"][method],
         "outcome" if method == "outcome_verifier" else "step" if method == "step_verifier" else "none",
         1 if method.startswith("direct_") else 3)
        for method in config.run["conditions"]
    ]
    return [
        TrialResult(
            run_id="",
            trial_id=_trial_id(question.question_id, method, repetition),
            dataset=question.dataset,
            question_id=question.question_id,
            method=method,
            repetition=repetition,
            strategy=strategy,
            solver_effort=effort,
            verifier_strength=strength,
            candidate_count=count,
            seed=(matrix["seeds"][repetition - 1] if matrix and matrix.get("seeds") else None),
        ).to_dict()
        for question in questions
        for repetition in range(1, int(config.run["repetitions"]) + 1)
        for method, strategy, effort, strength, count in conditions
    ]


def _request_seed(trial: dict[str, Any], role: str, candidate_id: str | None) -> int | None:
    if trial.get("seed") is None:
        return None
    payload = json.dumps([trial["seed"], trial["question_id"], trial["method"], role, candidate_id])
    return int.from_bytes(hashlib.sha256(payload.encode()).digest()[:4], "big") & 0x7FFFFFFF


def _usd_cost(config: Config, cost_cny: Decimal | str) -> str | None:
    rate = config.budget.get("usd_per_cny")
    return money(Decimal(str(cost_cny)) * Decimal(str(rate))) if rate is not None else None


def _prior_project_spend(config: Config, run_dir: Path) -> Decimal:
    directories = {path.parent.resolve() for path in config.output_root.glob("*/status.json")} if not config.mock_api else set()
    directories.update((config.root / path).resolve() for path in config.budget.get("prior_run_dirs", []))
    total = Decimal(str(config.budget.get("external_spend_cny", "0")))
    for directory in sorted(directories):
        if directory == run_dir.resolve() or (directory / "replay_provenance.json").exists():
            continue
        saved = json.loads((directory / "run_manifest.json").read_text(encoding="utf-8"))
        if saved["effective_config_without_secrets"]["api"]["mock_api"] != config.mock_api:
            continue
        status = read_status(directory)
        if not status.get("unknown_cost_resolved", True) or status.get("active_calls"):
            raise ValueError(f"Resolve prior run billing before starting a new run: {directory.name}")
        if not config.mock_api and status["status"] in {"running", "created"}:
            raise ValueError("Do not run concurrent paid experiments against the same project budget")
        total += Decimal(str(status.get("total_cost_cny", "0")))
    return total


def _manifest(config: Config, run_id: str, questions: list, price: Any, total_trials: int) -> dict[str, Any]:
    dataset_files = {}
    for path in (config.question_file, config.answer_file, config.price_snapshot_path):
        if path.exists():
            dataset_files[str(path.relative_to(config.root))] = sha256_file(path)
    prompt_versions = {
        version: prompt_hash(template)
        for version, template in TEMPLATES.items()
    }
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=config.root, capture_output=True, text=True, check=False,
    )
    matrix = config.raw.get("matrix") or {}
    candidate_policy = (
        "shared_per_effort_seed"
        if matrix.get("share_candidates_across_verifiers", False)
        else "independent_per_condition"
    )
    return {
        "run_id": run_id,
        "protocol_version": 2,
        "candidate_policy": candidate_policy,
        "verifier_policy": "independent_per_candidate",
        "seed_derivation": "sha256([seed, question_id, condition, role, candidate_id]) first 31 bits",
        "matrix": config.raw.get("matrix"),
        "sampling_capability_source": config.api.get("sampling_capability_source"),
        "cost_basis": "usage_times_frozen_CNY_rates; optional dated USD conversion, not an invoice",
        "created_at_utc": utc_now(),
        "git_commit_or_null": revision.stdout.strip() if revision.returncode == 0 else None,
        "source_code_sha256": {
            str(path.relative_to(config.root)): sha256_file(path)
            for path in sorted((config.root / "src" / "a6_scaling").glob("*.py"))
        },
        "source_config_path": str(config.source_path),
        "dataset_files_and_sha256": dataset_files,
        "question_ids": [question.question_id for question in questions],
        "prompt_versions_and_sha256": prompt_versions,
        "prompt_templates": dict(TEMPLATES),
        "model_parameters": {
            "model": config.api["model"],
            "base_url": config.api["base_url"],
            "top_p": config.api["top_p"],
            "reasoning_effort": config.api.get("reasoning_effort", {}),
            "timeout_seconds": config.api["timeout_seconds"],
            "thinking": {"type": "enabled" if config.api.get("thinking_enabled", True) else "disabled"},
            "temperature": config.api.get("temperature"),
            "seed_supported": config.api.get("seed_supported", False),
            "model_version": config.api.get("model_version"),
            "pinned_model": config.api.get("pinned_model", False),
            "samples_per_request": 1,
            "sdk_max_retries": 0,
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


def _restore_config(manifest: dict[str, Any]) -> Config:
    effective = manifest["effective_config_without_secrets"]
    raw = {key: value for key, value in effective.items() if key != "paths"}
    config = Config(
        Path(effective["paths"]["project_root"]), Path(manifest["source_config_path"]), raw,
        raw["dataset"], raw["run"], raw["api"], raw["budget"], raw["scoring"],
    )
    if config.config_sha256() != manifest["config_sha256"]:
        raise ValueError("Saved config hash differs from the manifest")
    root = project_root()
    config = Config(root, root / "configs" / config.source_path.name, raw,
                    raw["dataset"], raw["run"], raw["api"], raw["budget"], raw["scoring"])
    for relative, expected_hash in manifest["dataset_files_and_sha256"].items():
        path = root / relative
        if not path.exists() or sha256_file(path) != expected_hash:
            raise ValueError(f"Frozen input hash mismatch: {relative}")
    for version, expected_hash in manifest["prompt_versions_and_sha256"].items():
        if version not in TEMPLATES or prompt_hash(TEMPLATES[version]) != expected_hash:
            raise ValueError("Prompt templates differ from the frozen run")
    return config


def _write_manifest_state(run_dir: Path, manifest: dict[str, Any], status: dict[str, Any]) -> None:
    manifest = dict(manifest)
    for field in ("status", "completed_trials", "total_trials", "total_cost_cny", "unknown_cost_cny", "unknown_cost_resolved", "prior_spend_cny", "project_total_cost_cny"):
        manifest[field] = status.get(field, manifest.get(field))
    write_manifest(run_dir, manifest)


def _update_status(run_dir: Path, status: dict[str, Any], budget: BudgetState, trials: list[dict[str, Any]]) -> None:
    status["completed_trials"] = sum(1 for trial in trials if trial["trial_status"] in {"completed", "failed"})
    status["total_cost_cny"] = money(budget.confirmed_cny - Decimal(str(status.get("prior_spend_cny", "0"))))
    status["project_total_cost_cny"] = money(budget.confirmed_cny + budget.unknown_cny)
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
    prior_spend = _prior_project_spend(config, run_dir)
    status["prior_spend_cny"] = money(prior_spend)
    confirmed += prior_spend
    budget = BudgetState(
        Decimal(str(config.budget["hard_limit_cny"])),
        Decimal(str(config.budget["pause_at_cny"])),
        Decimal(str(config.budget["no_new_batch_at_cny"])),
        confirmed,
        unknown,
        confirm_budget,
    )
    if status.get("active_calls"):
        terminal_ids = {call["call_id"] for call in calls if call.get("error_type") != "unknown_outcome"}
        status["active_calls"] = [active for active in status["active_calls"] if active["call_id"] not in terminal_ids]
    if status.get("active_calls"):
        for active in status["active_calls"]:
            active["state"] = "unknown_outcome"
        status["status"] = "paused_unknown_outcome"
        status["unknown_cost_resolved"] = False
        write_status(run_dir, status)
        _write_manifest_state(run_dir, manifest, status)
        return
    if not budget.can_start_request():
        status["status"] = budget.state()
        _update_status(run_dir, status, budget, trials)
        _write_manifest_state(run_dir, manifest, status)
        return
    client = build_client(config)
    call_lock = RLock()

    for trial in trials:
        if trial["trial_status"] in {"completed", "failed"}:
            continue
        if not budget.can_start_request():
            status["status"] = budget.state()
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)
            break
        question = questions[trial["question_id"]]
        trial["trial_status"] = "running"
        _save_trials(run_dir, trials)
        status["status"] = "running"
        _update_status(run_dir, status, budget, trials)

        def invoke(prompt: str, role: str, candidate_id: str | None, effort: str, prompt_version: str, prompt_sha: str) -> dict[str, Any]:
            nonlocal status, budget
            share_pool = bool((config.raw.get("matrix") or {}).get("share_candidates_across_verifiers", False))
            with call_lock:
                recorded_calls = read_jsonl(run_dir / "api_calls.jsonl")
            existing = next(
                (
                    call
                    for call in recorded_calls
                    if call.get("trial_id") == trial["trial_id"]
                    and call.get("role") == role
                    and call.get("candidate_id") == candidate_id
                    and call.get("prompt_sha256") == prompt_sha
                    and not call.get("error_type")
                ),
                None,
            )
            shared_solver = (
                next(
                    (
                        call
                        for call in recorded_calls
                        if call.get("question_id") == question.question_id
                        and call.get("repetition") == trial["repetition"]
                        and call.get("reasoning_effort") == effort
                        and call.get("role") == "solver"
                        and call.get("candidate_id") == candidate_id
                        and call.get("prompt_sha256") == prompt_sha
                        and not call.get("error_type")
                    ),
                    None,
                )
                if share_pool and role == "solver" and existing is None
                else None
            )
            reused = existing if (existing and resume) else shared_solver
            if reused:
                parsed_existing = (
                    parse_answer(reused.get("visible_response_text", ""), question.answer_type, reused.get("finish_reason"))
                    if role == "solver"
                    else None
                )
                return {
                    "call_id": reused["call_id"],
                    "text": reused.get("visible_response_text", ""),
                    "raw_answer": parsed_existing.raw_answer if parsed_existing else "",
                    "normalized_answer": parsed_existing.normalized_answer if parsed_existing else None,
                    "parse_status": parsed_existing.parse_status if parsed_existing else "not_applicable",
                    "input_tokens": int(reused.get("input_tokens", 0)),
                    "output_tokens": int(reused.get("output_tokens", 0)),
                    "total_cost_cny": str(reused.get("total_cost_cny", "0")),
                    "finish_reason": reused.get("finish_reason"),
                }
            prior_unknown = next(
                (
                    call
                    for call in recorded_calls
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
                with call_lock:
                    if any(item.get("state") == "unknown_outcome" for item in status["active_calls"]):
                        raise ClientError("Another request has an unresolved outcome", unknown_outcome=True)
                    if not budget.can_start_request():
                        raise BudgetPaused("Budget threshold reached before new request")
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
                        seed=_request_seed(trial, role, candidate_id),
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
                        top_p=float(config.api["top_p"]),
                        seed=trial.get("seed"),
                        request_seed=_request_seed(trial, role, candidate_id),
                        temperature=config.api.get("temperature"),
                        request_parameters=request_parameters(config, effort, _request_seed(trial, role, candidate_id)),
                        model_version=config.api.get("model_version"),
                        prompt_version=prompt_version,
                        prompt_sha256=prompt_sha,
                        input_tokens=int(response.usage.get("prompt_tokens", response.usage.get("input_tokens", 0)) or 0),
                        output_tokens=int(response.usage.get("completion_tokens", response.usage.get("output_tokens", 0)) or 0),
                        cached_input_tokens=int(
                            response.usage.get(
                                "prompt_cache_hit_tokens",
                                response.usage.get(
                                    "cached_input_tokens",
                                    (response.usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                                ),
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
                        reasoning_content_saved=False,
                    )
                    with call_lock:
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
                        "finish_reason": response.finish_reason,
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
                        top_p=float(config.api["top_p"]),
                        seed=trial.get("seed"),
                        request_seed=_request_seed(trial, role, candidate_id),
                        temperature=config.api.get("temperature"),
                        request_parameters=request_parameters(config, effort, _request_seed(trial, role, candidate_id)),
                        model_version=config.api.get("model_version"),
                        prompt_version=prompt_version,
                        prompt_sha256=prompt_sha,
                        error_type="unknown_outcome" if exc.unknown_outcome else "client_error",
                        error_message=str(exc),
                        reasoning_content_saved=False,
                    )
                    with call_lock:
                        append_call(run_dir, record)
                        if exc.unknown_outcome:
                            for active in status["active_calls"]:
                                if active["call_id"] == call_id:
                                    active["state"] = "unknown_outcome"
                            status["status"] = "paused_unknown_outcome"
                            status["unknown_cost_resolved"] = False
                        else:
                            status["active_calls"] = [item for item in status["active_calls"] if item["call_id"] != call_id]
                        _update_status(run_dir, status, budget, trials)
                    if exc.unknown_outcome:
                        raise
                    if not (exc.retryable and attempt == 0):
                        raise
                    retry_of = call_id
            raise last_error or ClientError("request failed")

        try:
            result: StrategyResult = execute_strategy(
                question,
                trial["strategy"],
                int(trial["repetition"]),
                invoke,
                config.api["reasoning_effort"],
                max_concurrency=int(config.run["max_concurrency"]),
                solver_effort=trial["solver_effort"],
                verifier_effort=config.raw.get("matrix", {}).get("verifier_effort", config.api["reasoning_effort"][trial["strategy"]]),
                candidate_count=trial["candidate_count"],
            )
            call_index = {call["call_id"]: call for call in read_jsonl(run_dir / "api_calls.jsonl")}
            measured_latency_ms = _method_latency_ms([call_index[call_id] for call_id in result.call_ids if call_id in call_index])
            trial.update(
                {
                    "candidate_ids": result.candidate_ids,
                    "selected_candidate_id": result.selected_candidate_id,
                    "candidate_answers": result.candidate_answers,
                    "candidate_scores": result.candidate_scores,
                    "verifier_details": result.verifier_details,
                    "candidate_correct": {
                        str(call_index[call_id]["candidate_id"]): score_answer(
                            question, parse_answer(call_index[call_id]["visible_response_text"], question.answer_type, call_index[call_id].get("finish_reason"))
                        )
                        for call_id in result.call_ids if call_index[call_id]["role"] == "solver"
                    },
                    "reasoning_tokens": sum(int(call_index[call_id].get("reasoning_tokens", 0)) for call_id in result.call_ids),
                    "total_cost_usd": _usd_cost(config, result.total_cost_cny),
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
            for active in status["active_calls"]:
                active["state"] = "unknown_outcome"
            active_unknown = bool(status["active_calls"])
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
            status["status"] = "paused_unknown_outcome" if exc.unknown_outcome else "failed"
            _save_trials(run_dir, trials)
            _update_status(run_dir, status, budget, trials)
            _write_manifest_state(run_dir, manifest, status)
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
    if status.get("unknown_cost_resolved", True) and not status.get("active_calls"):
        score_run(run_dir)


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
    config = _restore_config(manifest)
    if manifest.get("protocol_version", 1) < 2:
        raise ValueError("Legacy runs are replay-only; start a new run for the independent-verifier protocol")
    status = read_status(run_dir)
    if status["status"] == "paused_budget" and not confirm_budget:
        raise RuntimeError("Run is paused at a budget threshold; use --confirm-budget")
    total_cost = Decimal(status.get("total_cost_cny", "0")) + _prior_project_spend(config, run_dir)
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


def score_run(run_dir: str | Path, output_dir: str | Path | None = None) -> dict[str, Any]:
    run_dir = Path(run_dir).resolve()
    target = Path(output_dir).resolve() if output_dir is not None else run_dir
    if output_dir is not None and (target == run_dir or target.exists()):
        raise FileExistsError("Replay output must be a new directory, separate from the original run")
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    config = _restore_config(manifest)
    price = load_price_snapshot(config)
    protocol_v2 = manifest.get("protocol_version", 1) >= 2
    status = read_status(run_dir)
    if not status.get("unknown_cost_resolved", True) or status.get("active_calls"):
        raise ValueError("Resolve unknown billing outcomes before scoring")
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
        method = trial.get("strategy") or trial["method"]
        expected_calls = int(trial.get("candidate_count") or (1 if method.startswith("direct_") else 3))
        is_verifier = method in {"outcome_verifier", "step_verifier"}
        question = questions[trial["question_id"]]
        own_calls = calls_by_trial.get(trial["trial_id"], [])
        successful = [call for call in own_calls if not call.get("error_type")]
        solver_calls = [call for call in successful if call.get("role") == "solver"]
        verifier_calls = [call for call in successful if call.get("role") == "verifier"]
        shared_v2 = protocol_v2 and manifest.get("candidate_policy") == "shared_per_effort_seed"
        if is_verifier and not protocol_v2:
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
        elif shared_v2 and len(solver_calls) < expected_calls:
            trial_effort = trial.get("solver_effort") or config.api["reasoning_effort"].get(method, "")
            by_candidate: dict[str, dict[str, Any]] = {
                str(call.get("candidate_id") or ""): call for call in solver_calls
            }
            for call in calls:
                cid = str(call.get("candidate_id") or "")
                if (
                    cid
                    and cid not in by_candidate
                    and call.get("question_id") == question.question_id
                    and call.get("repetition") == trial["repetition"]
                    and call.get("reasoning_effort") == trial_effort
                    and call.get("role") == "solver"
                    and not call.get("error_type")
                ):
                    by_candidate[cid] = call
            pool_calls = list(by_candidate.values())
        else:
            pool_calls = solver_calls
        pool_calls.sort(key=lambda call: str(call.get("candidate_id", "")))
        parsed_candidates = []
        candidate_answers: dict[str, str | None] = {}
        candidate_correct: dict[str, bool] = {}
        for call in pool_calls:
            parsed = parse_answer(
                call.get("visible_response_text", ""),
                question.answer_type,
                call.get("finish_reason"),
            )
            candidate_id = str(call.get("candidate_id") or "")
            candidate_answers[candidate_id] = parsed.normalized_answer
            candidate_correct[candidate_id] = score_answer(question, parsed)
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
        candidate_scores = {}
        verifier_details = {}
        if method in {"direct_low", "direct_high"} and parsed_candidates:
            selected_id = parsed_candidates[0]["candidate_id"]
            selected_answer = parsed_candidates[0]["normalized_answer"]
        elif method == "self_consistency_3" and len(parsed_candidates) == expected_calls:
            selected_id, selected_answer, failure = majority_vote(parsed_candidates)
        elif is_verifier and len(parsed_candidates) == expected_calls and verifier_calls:
            if protocol_v2:
                for call in verifier_calls:
                    score, details, _ = parse_verifier_score(
                        call.get("visible_response_text", ""), step=method == "step_verifier", finish_reason=call.get("finish_reason")
                    )
                    candidate_scores[str(call["candidate_id"])] = score
                    verifier_details[str(call["candidate_id"])] = details
                selected_id, selected_answer, failure = choose_scored_candidate(parsed_candidates, candidate_scores)
            else:
                selected_id, failure = choose_verifier_candidate(
                    verifier_calls[-1].get("visible_response_text", ""), parsed_candidates, verifier_calls[-1].get("finish_reason")
                )
                selected_answer = next(
                    (candidate["normalized_answer"] for candidate in parsed_candidates if candidate["candidate_id"] == selected_id), None
                )
        selected = next((candidate for candidate in parsed_candidates if candidate["candidate_id"] == selected_id), None)
        selected_raw = selected["raw_answer"] if selected else ""
        parse_status = "valid" if selected and selected_answer is not None else "invalid"
        used_calls = list(pool_calls)
        if method in {"direct_low", "direct_high"}:
            used_calls = pool_calls[:1]
        if is_verifier:
            used_calls += verifier_calls if protocol_v2 else verifier_calls[-1:]
        expected_ids = {f"candidate-{index}" for index in range(1, expected_calls + 1)}
        complete = set(candidate_answers) == expected_ids and (
            not is_verifier or (set(candidate_scores) == expected_ids if protocol_v2 else bool(verifier_calls))
        )
        if protocol_v2:
            if shared_v2:
                seen_ids = {call["call_id"] for call in pool_calls}
                used_calls = list(pool_calls) + [call for call in own_calls if call["call_id"] not in seen_ids]
            else:
                used_calls = own_calls
        cost = sum((
            calculate_cost(call["usage_raw"], price)[2]
            if call.get("usage_raw") else Decimal(str(call.get("total_cost_cny", "0")))
            for call in used_calls
        ), Decimal("0")) + resolved_costs.get(trial["trial_id"], Decimal("0"))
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
                "candidate_correct": candidate_correct,
                "candidate_scores": candidate_scores,
                "verifier_details": verifier_details,
                "candidate_count": expected_calls,
                "strategy": method,
                "solver_effort": trial.get("solver_effort") or config.api["reasoning_effort"].get(method, ""),
                "verifier_strength": "outcome" if method == "outcome_verifier" else "step" if method == "step_verifier" else "none",
                "reasoning_tokens": sum(int(call.get("reasoning_tokens", 0)) for call in used_calls),
                "total_cost_usd": _usd_cost(config, cost),
                "selected_answer_raw": selected_raw,
                "selected_answer_normalized": selected_answer,
                "trial_status": trial_status,
                "parse_status": parse_status,
                "is_correct": trial_status == "completed" and score_answer(
                    question,
                    ParsedAnswer(selected_raw, selected_answer, parse_status),
                ),
                "call_ids": [call["call_id"] for call in used_calls],
                "end_to_end_latency_ms": _method_latency_ms(used_calls),
                "input_tokens": sum(int(call.get("input_tokens", 0)) for call in used_calls),
                "output_tokens": sum(int(call.get("output_tokens", 0)) for call in used_calls),
                "total_cost_cny": money(cost),
                "failure_category": failure or ("parse_failure" if parse_status != "valid" else None),
            }
        )
        trials.append(trial)
    if target != run_dir:
        target.mkdir(parents=True, exist_ok=False)
        for filename in ("run_manifest.json", "status.json", "api_calls.jsonl", "run_events.jsonl"):
            source = run_dir / filename
            if source.exists():
                shutil.copyfile(source, target / filename)
        atomic_write_json(target / "replay_provenance.json", {
            "source_run": str(run_dir),
            "source_api_calls_sha256": sha256_file(run_dir / "api_calls.jsonl"),
            "protocol_version": manifest.get("protocol_version", 1),
        })
    _save_trials(target, trials)
    write_trials_csv(target, trials)
    return build_metrics(target)


def reproduce_run(run_dir: str | Path, output_dir: str | Path) -> dict[str, Any]:
    metrics = score_run(run_dir, output_dir=output_dir)
    plot_run(output_dir)
    return metrics


def plot_run(run_dir: str | Path) -> list[Path]:
    from .plots import plot_metrics

    return plot_metrics(Path(run_dir).resolve())


def status_summary(run_dir: str | Path) -> dict[str, Any]:
    return read_status(Path(run_dir).resolve())
