from __future__ import annotations

import csv
import json
import os
import tempfile
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .schemas import CallRecord, TrialResult


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=True, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Malformed JSONL at {path}:{line_number}") from exc
    return rows


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=True, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_call(run_dir: Path, record: CallRecord | dict[str, Any]) -> None:
    value = record.to_dict() if isinstance(record, CallRecord) else record
    append_jsonl(run_dir / "api_calls.jsonl", value)


def append_event(run_dir: Path, event_type: str, **fields: Any) -> None:
    append_jsonl(
        run_dir / "run_events.jsonl",
        {
            "run_id": fields.pop("run_id", run_dir.name),
            "event_id": fields.pop("event_id", f"event-{uuid.uuid4().hex}"),
            "event_type": event_type,
            "at_utc": utc_now(),
            "trial_id": fields.pop("trial_id", None),
            "call_id": fields.pop("call_id", None),
            "resolved_cost_cny": str(fields.pop("resolved_cost_cny", "0")),
            "operator_decision": fields.pop("operator_decision", None),
            "description": fields.pop("description", event_type.replace("_", " ")),
            **fields,
        },
    )


def read_status(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "status.json"
    if not path.exists():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def write_status(run_dir: Path, status: dict[str, Any]) -> None:
    status = dict(status)
    status["updated_at_utc"] = utc_now()
    atomic_write_json(run_dir / "status.json", status)


def write_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    atomic_write_json(run_dir / "run_manifest.json", manifest)


TRIAL_FIELDS = [
    "run_id",
    "trial_id",
    "dataset",
    "question_id",
    "method",
    "repetition",
    "candidate_ids",
    "selected_candidate_id",
    "candidate_answers",
    "selected_answer_raw",
    "selected_answer_normalized",
    "trial_status",
    "parse_status",
    "is_correct",
    "call_ids",
    "end_to_end_latency_ms",
    "input_tokens",
    "output_tokens",
    "total_cost_cny",
    "failure_category",
    "strategy",
    "solver_effort",
    "verifier_strength",
    "seed",
    "candidate_count",
    "candidate_correct",
    "candidate_scores",
    "verifier_details",
    "reasoning_tokens",
    "total_cost_usd",
]


def write_trials_csv(run_dir: Path, trials: Iterable[TrialResult | dict[str, Any]]) -> None:
    path = run_dir / "trials.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TRIAL_FIELDS)
        writer.writeheader()
        for trial in trials:
            row = trial.to_dict() if isinstance(trial, TrialResult) else dict(trial)
            for field in ("candidate_ids", "call_ids"):
                row[field] = json.dumps(row.get(field, []), ensure_ascii=True, sort_keys=True)
            for field in ("candidate_answers", "candidate_correct", "candidate_scores", "verifier_details"):
                row[field] = json.dumps(row.get(field, {}), ensure_ascii=True, sort_keys=True)
            writer.writerow({field: row.get(field, "") for field in TRIAL_FIELDS})
