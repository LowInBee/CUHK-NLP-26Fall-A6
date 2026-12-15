from __future__ import annotations

import re
from fractions import Fraction

from .schemas import ParsedAnswer


_FINAL_RE = re.compile(r"(?im)^\s*FINAL_ANSWER\s*:\s*(.*?)\s*$")
_FALLBACK_RE = re.compile(r"(?is)(?:final answer|answer)\s*(?:is|:)\s*([^\n]+)")


def _strip_math_delimiters(value: str) -> str:
    value = value.strip()
    if value.startswith("**") and value.endswith("**") and len(value) > 4:
        value = value[2:-2].strip()
    elif value.endswith("**") and not value.startswith("**"):
        value = value[:-2].strip()
    if value.startswith("`") and value.endswith("`") and len(value) > 2:
        value = value[1:-1].strip()
    for left, right in (("$$", "$$"), ("$", "$"), (r"\(", r"\)"), (r"\[", r"\]")):
        if value.startswith(left) and value.endswith(right) and len(value) > len(left) + len(right):
            return value[len(left):-len(right)].strip()
    return value


def _normalize_integer(value: str) -> str | None:
    value = _strip_math_delimiters(value)
    boxed = re.fullmatch(r"\\boxed\s*\{([^{}]+)\}", value)
    if boxed:
        value = boxed.group(1).strip()
    value = value.replace(",", "")
    if not re.fullmatch(r"[+-]?\d+", value):
        return None
    try:
        return str(int(value))
    except ValueError:
        return None


def _normalize_math(value: str) -> str | None:
    value = _strip_math_delimiters(value)
    value = value.replace("°", r"^\circ")
    value = re.sub(r"√\s*\(([^()]+)\)", r"\\sqrt{\1}", value)
    value = re.sub(r"√\s*([A-Za-z0-9]+)", r"\\sqrt{\1}", value)
    value = re.sub(r"\\boxed\s*\{([^{}]*)\}", r"\1", value)
    value = re.sub(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", value)
    value = value.replace("$", "").replace(" ", "").replace(r"\left", "").replace(r"\right", "")
    if not value or "\n" in value:
        return None
    delimiters = {"(": ")", "[": "]", "{": "}"}
    stack = []
    # Half-open intervals intentionally mix the outer bracket types.
    validation_value = value
    if value[0] in "([" and value[-1] in ")]" and "," in value:
        validation_value = "(" + value[1:-1] + ")"
    for character in validation_value:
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
    if finish_reason not in {None, "stop"}:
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

