from __future__ import annotations

from collections import Counter
from typing import Iterable

from .prompts import extract_selected_candidate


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


def choose_verifier_candidate(verifier_text: str, candidates: Iterable[dict]) -> tuple[str | None, str | None]:
    valid_ids = {str(candidate["candidate_id"]) for candidate in candidates}
    selected = extract_selected_candidate(verifier_text)
    if selected is None:
        return None, "invalid_verifier_output"
    if selected not in valid_ids:
        return None, "verifier_selected_missing_candidate"
    return selected, None

