from __future__ import annotations

import hashlib
import re

TEMPLATES = {
    "solver_low_v1": (
        "Solve the following competition mathematics problem carefully. "
        "Use low reasoning effort. Show concise visible steps and finish with exactly one line "
        "formatted as FINAL_ANSWER: <answer>.\n\nProblem:\n{statement}"
    ),
    "solver_high_v1": (
        "Solve the following competition mathematics problem rigorously. "
        "Show your visible reasoning and finish with exactly one line formatted as "
        "FINAL_ANSWER: <answer>.\n\nProblem:\n{statement}"
    ),
    "solver_candidate_v1": (
        "Independently solve the following competition mathematics problem. "
        "Show your visible reasoning and finish with exactly one line formatted as "
        "FINAL_ANSWER: <answer>.\n\nProblem:\n{statement}"
    ),
    "outcome_verifier_v1": (
        "You are an outcome verifier. Given a problem and candidate final answers, choose the "
        "candidate most likely to be correct without using a reference answer. Return exactly "
        "SELECTED_CANDIDATE: <candidate_id>\nCONFIDENCE: <0-1>\nCRITERION: <brief reason>.\n\n"
        "Problem:\n{statement}\n\nCandidates:\n{candidates}"
    ),
    "step_verifier_v1": (
        "You are a step verifier. Check each candidate's visible steps for logical validity and "
        "choose the strongest candidate without using a reference answer. Return exactly "
        "SELECTED_CANDIDATE: <candidate_id>\nCONFIDENCE: <0-1>\nCRITERION: <brief reason>.\n\n"
        "Problem:\n{statement}\n\nCandidates:\n{candidates}"
    ),
}


def prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def render_solver(statement: str, reasoning_effort: str, candidate: bool = False) -> tuple[str, str, str]:
    version = "solver_low_v1" if reasoning_effort == "low" else "solver_candidate_v1" if candidate else "solver_high_v1"
    text = TEMPLATES[version].format(statement=statement)
    return version, prompt_hash(text), text


def render_verifier(statement: str, candidates: list[dict], step: bool) -> tuple[str, str, str]:
    version = "step_verifier_v1" if step else "outcome_verifier_v1"
    rendered = "\n\n".join(
        f"{candidate['candidate_id']}: {candidate.get('answer', candidate.get('raw_answer', ''))}\n{candidate.get('text', '') if step else ''}"
        for candidate in candidates
    )
    text = TEMPLATES[version].format(statement=statement, candidates=rendered)
    return version, prompt_hash(text), text


def extract_selected_candidate(text: str) -> str | None:
    match = re.search(r"(?im)^\s*SELECTED_CANDIDATE\s*:\s*([A-Za-z0-9_.-]+)\s*$", text)
    return match.group(1) if match else None
