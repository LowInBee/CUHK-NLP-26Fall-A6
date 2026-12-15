from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Iterable, Mapping

from .prompts import extract_selected_candidate


def _valid_score(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1 and math.isfinite(value)


def _nonempty_reason(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON constant: {value}")


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_verifier_score(
    text: str, step: bool = False, finish_reason: str | None = None,
) -> tuple[float | None, dict, str | None]:
    """Validate a single score without repairing missing or malformed fields."""
    failure = "invalid_verifier_finish_reason" if finish_reason not in {None, "stop"} else None
    if not isinstance(text, str):
        return None, {}, failure or "invalid_verifier_output"
    text = text.strip()
    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text, re.I | re.S)
    if fenced:
        text = fenced.group(1)
    try:
        details = json.loads(
            text, parse_constant=_reject_json_constant, object_pairs_hook=_unique_json_object,
        )
    except (ValueError, RecursionError):
        return None, {}, failure or "invalid_verifier_output"
    if not isinstance(details, dict):
        return None, {}, failure or "invalid_verifier_output"
    if failure:
        return None, details, failure
    if not _valid_score(details.get("score")) or not _nonempty_reason(details.get("reason")):
        return None, details, "invalid_verifier_output"
    if step:
        steps = details.get("steps")
        if not isinstance(steps, list) or not steps:
            return None, details, "invalid_verifier_output"
        for item in steps:
            if (
                not isinstance(item, dict)
                or type(item.get("index")) is not int
                or item["index"] <= 0
                or not _valid_score(item.get("score"))
                or not _nonempty_reason(item.get("reason"))
            ):
                return None, details, "invalid_verifier_output"
    return float(details["score"]), details, None


def choose_scored_candidate(
    candidates: Iterable[dict], scores: Mapping[str, float | None],
) -> tuple[str | None, str | None, str | None]:
    """Require all scores, then rank parseable candidates by score and candidate ID."""
    candidates = list(candidates)
    if any(not _valid_score(scores.get(str(c["candidate_id"]))) for c in candidates):
        return None, None, "invalid_verifier_output"
    usable = [
        candidate for candidate in candidates
        if candidate.get("normalized_answer") is not None
        and candidate.get("parse_status", "valid") == "valid"
    ]
    if not usable:
        return None, None, "no_valid_candidates"
    selected = min(usable, key=lambda c: (-scores[str(c["candidate_id"])], str(c["candidate_id"])))
    return str(selected["candidate_id"]), str(selected["normalized_answer"]), None


def majority_vote(candidates: Iterable[dict]) -> tuple[str | None, str | None, str | None]:
    candidates = list(candidates)
    usable = [c for c in candidates if c.get("normalized_answer") is not None]
    if not usable:
        return None, None, "no_valid_candidates"
    grouped: dict[str, list[str]] = {}
    for candidate in usable:
        answer = str(candidate["normalized_answer"])
        grouped.setdefault(answer, []).append(str(candidate["candidate_id"]))
    counts = Counter({answer: len(ids) for answer, ids in grouped.items()})
    best_count = max(counts.values())
    best_answers = sorted(answer for answer, count in counts.items() if count == best_count)
    selected_id = min(candidate_id for answer in best_answers for candidate_id in grouped[answer])
    answer = next(str(candidate["normalized_answer"]) for candidate in candidates if str(candidate["candidate_id"]) == selected_id)
    return selected_id, answer, "tie_resolved_lexicographically" if len(best_answers) > 1 else None


def choose_verifier_candidate(
    verifier_text: str, candidates: Iterable[dict], finish_reason: str | None = None,
) -> tuple[str | None, str | None]:
    if finish_reason not in {None, "stop"}:
        return None, "invalid_verifier_finish_reason"
    valid_ids = {str(candidate["candidate_id"]) for candidate in candidates}
    selected = extract_selected_candidate(verifier_text)
    if selected is None:
        return None, "invalid_verifier_output"
    if selected not in valid_ids:
        return None, "verifier_selected_missing_candidate"
    return selected, None

