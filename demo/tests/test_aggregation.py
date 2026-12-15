import json
import unittest

from a6_scaling.aggregation import (
    choose_scored_candidate,
    choose_verifier_candidate,
    majority_vote,
    parse_verifier_score,
)


class AggregationTests(unittest.TestCase):
    def test_truncated_verifier_cannot_select_a_candidate(self):
        selected, failure = choose_verifier_candidate(
            "SELECTED_CANDIDATE: candidate-1", [{"candidate_id": "candidate-1"}], "length",
        )
        self.assertIsNone(selected)
        self.assertEqual(failure, "invalid_verifier_finish_reason")

    def test_vote_normalizes_and_ties_by_candidate_id(self):
        candidates = [
            {"candidate_id": "candidate-1", "normalized_answer": "9"},
            {"candidate_id": "candidate-2", "normalized_answer": "3"},
        ]
        self.assertEqual(majority_vote(candidates), ("candidate-1", "9", "tie_resolved_lexicographically"))

    def test_invalid_and_missing_verifier_selection(self):
        candidates = [{"candidate_id": "candidate-1"}]
        self.assertEqual(choose_verifier_candidate("SELECTED_CANDIDATE: candidate-9", candidates)[1], "verifier_selected_missing_candidate")
        self.assertEqual(choose_verifier_candidate("No selection", candidates)[1], "invalid_verifier_output")

    def test_valid_scores_and_standard_code_fences(self):
        for score in (0, 0.5, 1):
            details = {"score": score, "reason": "Checked the arithmetic."}
            text = json.dumps(details)
            for wrapped in (text, f"```json\n{text}\n```", f"```\n{text}\n```", f"```JSON\r\n{text}\r\n```"):
                with self.subTest(score=score, wrapped=wrapped):
                    parsed, actual, failure = parse_verifier_score(wrapped, finish_reason="stop")
                    self.assertIsInstance(parsed, float)
                    self.assertEqual((parsed, actual, failure), (float(score), details, None))

    def test_invalid_scores_are_not_coerced_or_repaired(self):
        for score in (True, False, None, "0.5", "NaN", -0.01, 1.01, float("nan"), float("inf"), -float("inf"), [], {}):
            with self.subTest(score=score):
                parsed, _, failure = parse_verifier_score(json.dumps({"score": score, "reason": "Assessment"}))
                self.assertIsNone(parsed)
                self.assertEqual(failure, "invalid_verifier_output")
        for text in (
            '{"score": 1e400, "reason": "overflow"}',
            '{"score": 0.5, "score": 0.9, "reason": "duplicate"}',
            '{"reason": "missing score"}',
            '{"score": 0.5}',
            '{"score": 0.5, "reason": ""}',
            '{"score": 0.5, "reason": "  "}',
            '{"score": 0.5, "reason": true}',
            '{"score": 0.5, "reason": null}',
            '{"score": 0.5, "reason": "ok",}',
            "{'score': 0.5, 'reason': 'not JSON'}",
            'Here is the score: {"score": 0.5, "reason": "prose"}',
            '{"score": 0.5, "reason": "ok"}\nextra text',
            "[]", "null", "false", "", "SELECTED_CANDIDATE: candidate-1",
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_verifier_score(text)[::2], (None, "invalid_verifier_output"))

    def test_step_score_requires_explicit_valid_steps(self):
        details = {
            "score": 0.8,
            "reason": "One step needs care.",
            "steps": [
                {"index": 1, "score": 1, "reason": "Valid substitution."},
                {"index": 2, "score": 0.6, "reason": "Conclusion is not fully justified."},
            ],
        }
        self.assertEqual(parse_verifier_score(json.dumps(details), step=True), (0.8, details, None))
        # The overall score must not silently be inferred from the step scores.
        missing_score = {key: value for key, value in details.items() if key != "score"}
        self.assertEqual(parse_verifier_score(json.dumps(missing_score), step=True)[::2], (None, "invalid_verifier_output"))
        for steps in (None, [], {}, "steps", [None], [1], [{}]):
            with self.subTest(steps=steps):
                invalid = {**details, "steps": steps}
                self.assertEqual(parse_verifier_score(json.dumps(invalid), step=True)[::2], (None, "invalid_verifier_output"))
        invalid_items = [
            {"score": 0.5, "reason": "Missing index"},
            {"index": 1, "reason": "Missing score"},
            {"index": 1, "score": 0.5},
        ]
        valid_item = details["steps"][0]
        invalid_items.extend({**valid_item, "index": value} for value in (0, -1, True, 1.0, "1", None))
        invalid_items.extend({**valid_item, "score": value} for value in (True, -0.1, 1.1, "0.5", float("nan"), float("inf")))
        invalid_items.extend({**valid_item, "reason": value} for value in ("", " ", None, 1))
        for item in invalid_items:
            with self.subTest(item=item):
                self.assertEqual(
                    parse_verifier_score(json.dumps({**details, "steps": [item]}), step=True)[::2],
                    (None, "invalid_verifier_output"),
                )
        self.assertEqual(
            parse_verifier_score('{"score": 0.5, "reason": "Missing steps"}', step=True)[::2],
            (None, "invalid_verifier_output"),
        )

    def test_truncated_score_is_invalid_even_when_json_is_complete(self):
        details = {"score": 0.9, "reason": "Looks valid but was truncated."}
        for finish_reason in ("length", "content_filter", "error"):
            with self.subTest(finish_reason=finish_reason):
                self.assertEqual(
                    parse_verifier_score(json.dumps(details), finish_reason=finish_reason),
                    (None, details, "invalid_verifier_finish_reason"),
                )

    def test_parsed_invalid_details_are_retained_without_defaults(self):
        details = {"reason": "No score supplied"}
        self.assertEqual(parse_verifier_score(json.dumps(details)), (None, details, "invalid_verifier_output"))

    def test_scored_selection_ranks_by_score_then_lexical_id(self):
        candidates = [
            {"candidate_id": "candidate-2", "normalized_answer": "9"},
            {"candidate_id": "candidate-10", "normalized_answer": "10"},
            {"candidate_id": "candidate-1", "normalized_answer": "42"},
        ]
        scores = {"candidate-2": 0.8, "candidate-10": 0.8, "candidate-1": 0.5}
        self.assertEqual(choose_scored_candidate(candidates, scores), ("candidate-10", "10", None))
        scores["candidate-1"] = 0.8
        self.assertEqual(choose_scored_candidate(candidates, scores), ("candidate-1", "42", None))
        scores["candidate-2"] = 0.9
        self.assertEqual(choose_scored_candidate(candidates, scores), ("candidate-2", "9", None))

    def test_all_candidates_need_valid_scores_including_unparseable_ones(self):
        candidates = [
            {"candidate_id": "candidate-1", "normalized_answer": "42"},
            {"candidate_id": "candidate-2", "normalized_answer": None},
        ]
        self.assertEqual(choose_scored_candidate(candidates, {"candidate-1": 0.9}), (None, None, "invalid_verifier_output"))
        for score in (None, True, False, "0.8", -1, 1.01, float("nan"), float("inf")):
            with self.subTest(score=score):
                self.assertEqual(
                    choose_scored_candidate(candidates, {"candidate-1": 0.9, "candidate-2": score}),
                    (None, None, "invalid_verifier_output"),
                )

    def test_unparseable_candidate_cannot_win_even_with_highest_score(self):
        candidates = [
            {"candidate_id": "candidate-1", "normalized_answer": "42", "parse_status": "invalid"},
            {"candidate_id": "candidate-2", "normalized_answer": None},
            {"candidate_id": "candidate-3", "normalized_answer": "41", "parse_status": "valid"},
        ]
        scores = {"candidate-1": 1, "candidate-2": 0.9, "candidate-3": 0.1}
        self.assertEqual(choose_scored_candidate(candidates, scores), ("candidate-3", "41", None))
        self.assertEqual(choose_scored_candidate(candidates[:2], scores), (None, None, "no_valid_candidates"))
        self.assertEqual(choose_scored_candidate([], {}), (None, None, "no_valid_candidates"))


if __name__ == "__main__":
    unittest.main()
