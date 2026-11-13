from __future__ import annotations

import re
from fractions import Fraction

from .schemas import ParsedAnswer


_FINAL_RE = re.compile(r"(?im)^\s*FINAL_ANSWER\s*:\s*(.*?)\s*$")
_FALLBACK_RE = re.compile(r"(?is)(?:final answer|answer)\s*(?:is|:)\s*([^\n]+)")


def _normalize_integer(value: str) -> str | None:
    value = value.strip().replace(",", "")
    if not re.fullmatch(r"[+-]?\d+", value):
        return None
    try:
        return str(int(value))
    except ValueError:
        return None


def _normalize_math(value: str) -> str | None:
    value = value.strip()
    value = re.sub(r"\\boxed\s*\{([^{}]*)\}", r"\1", value)
    value = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", value)
    value = value.replace("$", "").replace(" ", "")
    if not value or "\n" in value:
        return None
    delimiters = {"(": ")", "[": "]", "{": "}"}
    stack = []
    for character in value:
        if character in delimiters:
            stack.append(delimiters[character])
        elif character in delimiters.values():
            if not stack or stack.pop() != character:
                return None
        elif character == "," and not stack:
            return None
    if stack:
        return None
    try:
        if re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\d+/\d+)", value):
            return str(Fraction(value))
    except (ValueError, ZeroDivisionError):
        return None
    return value


def parse_answer(text: str, answer_type: str = "integer", finish_reason: str | None = None) -> ParsedAnswer:
    if finish_reason in {"length", "content_filter"}:
        return ParsedAnswer("", None, "invalid", f"finish_reason={finish_reason}")
    matches = _FINAL_RE.findall(text or "")
    if len(matches) > 1:
        return ParsedAnswer("", None, "invalid", "multiple FINAL_ANSWER lines")
    raw = matches[0].strip() if matches else None
    if raw is None:
        fallback = _FALLBACK_RE.findall(text or "")
        if len(fallback) == 1:
            raw = fallback[0].strip().rstrip(".")
        else:
            return ParsedAnswer("", None, "invalid", "missing FINAL_ANSWER")
    if not raw:
        return ParsedAnswer("", None, "invalid", "empty answer")
    normalized = _normalize_integer(raw) if answer_type == "integer" else _normalize_math(raw)
    if normalized is None:
        return ParsedAnswer(raw, None, "invalid", "answer format is not unambiguous")
    return ParsedAnswer(raw, normalized, "valid")

