from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from .schemas import ParsedAnswer, Question


MATH_EVALUATOR = "math-verify==0.9.0"


def math_evaluator_version() -> str | None:
    try:
        return version("math-verify")
    except PackageNotFoundError:
        return None


def _math_equivalent(gold: str, prediction: str) -> bool:
    from math_verify import parse, verify

    try:
        # ponytail: math-verify's Windows timeout uses multiprocessing; isolate parsing if hard limits are needed.
        options = {
            "fallback_mode": "no_fallback",
            "extraction_mode": "first_match",
            "parsing_timeout": None,
            "raise_on_error": True,
        }
        boxed_prefix = chr(92) + "boxed{"
        gold_values = parse(boxed_prefix + gold.strip() + "}", **options)
        prediction_values = parse(boxed_prefix + prediction.strip() + "}", **options)
        return bool(
            gold_values
            and prediction_values
            and verify(gold_values, prediction_values, timeout_seconds=None)
        )
    except Exception:
        return False


def score_answer(question: Question, parsed: ParsedAnswer) -> bool:
    if parsed.parse_status != "valid" or parsed.normalized_answer is None:
        return False
    if question.answer_type == "integer":
        try:
            return int(parsed.normalized_answer) == int(str(question.gold_answer).replace(",", "").strip())
        except ValueError:
            return False
    if math_evaluator_version() != "0.9.0":
        raise RuntimeError(f"{MATH_EVALUATOR} is required for MATH answer scoring")
    return _math_equivalent(str(question.gold_answer), parsed.raw_answer) or _math_equivalent(
        str(question.gold_answer), parsed.normalized_answer
    )


def parse_and_score(question: Question, text: str, finish_reason: str | None = None) -> ParsedAnswer:
    from .parsing import parse_answer

    parsed = parse_answer(text, question.answer_type, finish_reason)
    return parsed

