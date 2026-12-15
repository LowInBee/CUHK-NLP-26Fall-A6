import json
import unittest
from pathlib import Path
from threading import Barrier, get_ident
from types import SimpleNamespace

from a6_scaling.aggregation import parse_verifier_score
from a6_scaling.parsing import parse_answer
from a6_scaling.prompts import prompt_hash, render_candidate_verifier, render_solver, render_verifier
from a6_scaling.schemas import Question
from a6_scaling.strategies import execute_strategy
from demo.mock_api.fake_client import FakeClient


class StrategyTests(unittest.TestCase):
    question = Question("demo", "q1", "What is six times seven?", "__HIDDEN_GOLD_MARKER_42__")

    def recording_invoke(
        self, *, answers=None, scores=None, verifier_texts=None,
        solver_finishes=None, verifier_finishes=None,
    ):
        calls = []

        def invoke(prompt, role, candidate_id, effort, prompt_version, prompt_sha):
            calls.append({
                "prompt": prompt, "role": role, "candidate_id": candidate_id,
                "effort": effort, "version": prompt_version, "hash": prompt_sha,
                "thread": get_ident(),
            })
            call_id = f"call-{len(calls)}"
            finish_reason = (solver_finishes or {}).get(candidate_id, "stop") if role == "solver" else (verifier_finishes or {}).get(candidate_id, "stop")
            if role == "solver":
                answer = (answers or {}).get(candidate_id, "42")
                text = f"TRACE_ONLY_{candidate_id}\nFINAL_ANSWER: {answer}"
                parsed = parse_answer(text, finish_reason=finish_reason)
            else:
                score = (scores or {}).get(candidate_id, 0.9 / int(candidate_id.split("-")[-1]))
                details = {"score": score, "reason": "Mock assessment"}
                if prompt_version == "step_verifier_v2":
                    details["steps"] = [{"index": 1, "score": score, "reason": "Visible step checked"}]
                text = (verifier_texts or {}).get(candidate_id, json.dumps(details))
                parsed = None
            return {
                "call_id": call_id, "text": text,
                "raw_answer": parsed.raw_answer if parsed else "",
                "normalized_answer": parsed.normalized_answer if parsed else None,
                "parse_status": parsed.parse_status if parsed else "not_applicable",
                "finish_reason": finish_reason,
                "input_tokens": 2 if role == "solver" else 5,
                "output_tokens": 3 if role == "solver" else 7,
                "total_cost_cny": "0.01" if role == "solver" else "0.02",
            }

        return invoke, calls

    def test_candidates_run_concurrently_and_remain_in_id_order(self):
        barrier = Barrier(3, timeout=5)

        def invoke(prompt, role, candidate_id, effort, prompt_version, prompt_sha):
            barrier.wait()
            return {
                "call_id": candidate_id, "text": "FINAL_ANSWER: 42",
                "raw_answer": "42", "normalized_answer": "42", "parse_status": "valid",
                "input_tokens": 1, "output_tokens": 1, "total_cost_cny": "0",
            }

        result = execute_strategy(
            Question("demo", "q1", "What is 6 times 7?", "42"),
            "self_consistency_3", 1, invoke, {"self_consistency_3": "high"}, max_concurrency=3,
        )
        self.assertEqual(result.candidate_ids, ["candidate-1", "candidate-2", "candidate-3"])
        self.assertEqual(result.selected_answer_normalized, "42")
        self.assertEqual(result.candidate_scores, {})
        self.assertEqual(result.verifier_details, {})

    def test_configured_effort_is_used_for_solver_and_verifier_calls(self):
        invoke, calls = self.recording_invoke()
        execute_strategy(self.question, "outcome_verifier", 1, invoke, {"outcome_verifier": "low"})
        self.assertEqual([call["effort"] for call in calls], ["low"] * 6)

    def test_solver_and_verifier_efforts_are_independent(self):
        for overrides, solver, verifier in (
            ({"solver_effort": "low", "verifier_effort": "high"}, "low", "high"),
            ({"solver_effort": "low"}, "low", "high"),
            ({"verifier_effort": "low"}, "high", "low"),
        ):
            with self.subTest(overrides=overrides):
                invoke, calls = self.recording_invoke()
                execute_strategy(self.question, "step_verifier", 1, invoke, {"step_verifier": "high"}, **overrides)
                self.assertEqual([call["effort"] for call in calls], [solver] * 3 + [verifier] * 3)

    def test_same_answers_still_receive_three_independent_scores(self):
        for method in ("outcome_verifier", "step_verifier"):
            with self.subTest(method=method):
                invoke, calls = self.recording_invoke()
                result = execute_strategy(self.question, method, 1, invoke, {method: "high"}, max_concurrency=3)
                self.assertEqual([call["role"] for call in calls], ["solver"] * 3 + ["verifier"] * 3)
                verifiers = calls[3:]
                self.assertEqual([call["candidate_id"] for call in verifiers], result.candidate_ids)
                self.assertTrue(all(call["thread"] == get_ident() for call in verifiers))
                self.assertEqual(set(result.candidate_answers.values()), {"42"})
                self.assertEqual(set(result.candidate_scores), set(result.candidate_ids))
                self.assertEqual(set(result.verifier_details), set(result.candidate_ids))
                self.assertEqual(result.selected_candidate_id, "candidate-1")
                self.assertEqual(result.selected_answer_normalized, "42")
                self.assertEqual(result.parse_status, "valid")
                self.assertIsNone(result.failure_category)
                self.assertEqual(len(set(result.call_ids)), 6)
                self.assertEqual((result.input_tokens, result.output_tokens, result.total_cost_cny), (21, 30, "0.09"))
                for details in result.verifier_details.values():
                    self.assertTrue(details["reason"])
                    if method == "step_verifier":
                        self.assertEqual(details["steps"][0]["index"], 1)

    def test_verifier_prompts_never_include_gold_or_other_candidates(self):
        answers = {"candidate-1": "41001", "candidate-2": "42002", "candidate-3": "43003"}
        for method in ("outcome_verifier", "step_verifier"):
            with self.subTest(method=method):
                invoke, calls = self.recording_invoke(answers=answers)
                execute_strategy(self.question, method, 1, invoke, {method: "high"})
                for call in calls:
                    self.assertNotIn(self.question.gold_answer, call["prompt"])
                    self.assertEqual(call["hash"], prompt_hash(call["prompt"]))
                    if call["role"] != "verifier":
                        continue
                    candidate_id = call["candidate_id"]
                    self.assertIn(self.question.statement, call["prompt"])
                    self.assertIn(candidate_id, call["prompt"])
                    self.assertIn(answers[candidate_id], call["prompt"])
                    for other_id, other_answer in answers.items():
                        if other_id != candidate_id:
                            self.assertNotIn(other_id, call["prompt"])
                            self.assertNotIn(other_answer, call["prompt"])
                    if method == "outcome_verifier":
                        self.assertNotIn("TRACE_ONLY_", call["prompt"])
                    else:
                        self.assertIn(f"TRACE_ONLY_{candidate_id}", call["prompt"])

    def test_direct_only_generates_one_candidate_and_uses_unified_prompt(self):
        solver_prompts = []
        for method in ("direct_low", "direct_high"):
            invoke, calls = self.recording_invoke()
            result = execute_strategy(
                self.question, method, 1, invoke, {method: "low"},
                solver_effort="high", candidate_count=5,
            )
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["effort"], "high")
            self.assertEqual(calls[0]["version"], "solver_v2")
            self.assertEqual(result.candidate_ids, ["candidate-1"])
            self.assertEqual(result.call_ids, ["call-1"])
            self.assertEqual(result.candidate_scores, {})
            self.assertEqual(result.verifier_details, {})
            self.assertEqual((result.input_tokens, result.output_tokens, result.total_cost_cny), (2, 3, "0.01"))
            solver_prompts.append(calls[0]["prompt"])
        self.assertEqual(solver_prompts[0], solver_prompts[1])
        self.assertEqual(render_solver(self.question.statement)[2], solver_prompts[0])
        self.assertNotIn("low reasoning", solver_prompts[0])
        self.assertNotIn("high reasoning", solver_prompts[0])

    def test_each_method_generates_its_own_candidates_with_configured_count(self):
        invoke, calls = self.recording_invoke()
        for method in ("self_consistency_3", "outcome_verifier", "step_verifier"):
            result = execute_strategy(self.question, method, 1, invoke, {method: "high"}, candidate_count=5)
            self.assertEqual(len(result.candidate_ids), 5)
            self.assertEqual(len(result.call_ids), 5 if method == "self_consistency_3" else 10)
        self.assertEqual(len([call for call in calls if call["role"] == "solver"]), 15)
        self.assertEqual(len({call["prompt"] for call in calls if call["role"] == "solver"}), 1)

    def test_shared_pool_is_not_accepted(self):
        invoke, calls = self.recording_invoke()
        with self.assertRaises(TypeError):
            execute_strategy(self.question, "outcome_verifier", 1, invoke, {"outcome_verifier": "high"}, candidate_pool=[])
        self.assertEqual(calls, [])

    def test_invalid_verifier_output_fails_whole_trial_without_skipping_calls(self):
        for text in (
            "not JSON", '{"score": 0.9}', '{"score": true, "reason": "bad"}',
            '{"score": NaN, "reason": "bad"}', '{"score": 1.1, "reason": "bad"}',
        ):
            with self.subTest(text=text):
                invoke, calls = self.recording_invoke(verifier_texts={"candidate-1": text})
                result = execute_strategy(self.question, "outcome_verifier", 1, invoke, {"outcome_verifier": "high"})
                self.assertEqual(len(calls), 6)
                self.assertEqual(result.call_ids, [f"call-{index}" for index in range(1, 7)])
                self.assertEqual((result.input_tokens, result.output_tokens, result.total_cost_cny), (21, 30, "0.09"))
                self.assertIsNone(result.candidate_scores["candidate-1"])
                self.assertIsNotNone(result.candidate_scores["candidate-3"])
                self.assertEqual(result.failure_category, "invalid_verifier_output")
                self.assertEqual(result.parse_status, "invalid")
                self.assertIsNone(result.selected_candidate_id)
                self.assertIsNone(result.selected_answer_normalized)
                self.assertEqual(result.selected_answer_raw, "")

    def test_step_verifier_requires_steps_and_preserves_invalid_json_details(self):
        details = {"score": 0.9, "reason": "No step assessments"}
        invoke, calls = self.recording_invoke(verifier_texts={"candidate-1": json.dumps(details)})
        result = execute_strategy(self.question, "step_verifier", 1, invoke, {"step_verifier": "high"})
        self.assertEqual(len(calls), 6)
        self.assertEqual(result.verifier_details["candidate-1"], details)
        self.assertIsNone(result.candidate_scores["candidate-1"])
        self.assertEqual(result.failure_category, "invalid_verifier_output")

    def test_truncated_verifier_is_not_accepted(self):
        invoke, calls = self.recording_invoke(verifier_finishes={"candidate-1": "length"})
        result = execute_strategy(self.question, "outcome_verifier", 1, invoke, {"outcome_verifier": "high"})
        self.assertEqual(len(calls), 6)
        self.assertEqual(result.failure_category, "invalid_verifier_output")
        self.assertIsNone(result.candidate_scores["candidate-1"])
        self.assertIsNone(result.selected_answer_normalized)

    def test_truncated_solver_is_scored_but_cannot_be_selected(self):
        for method in ("outcome_verifier", "step_verifier"):
            with self.subTest(method=method):
                invoke, calls = self.recording_invoke(
                    answers={"candidate-1": "42", "candidate-2": "41", "candidate-3": "40"},
                    solver_finishes={"candidate-1": "length"},
                )
                result = execute_strategy(self.question, method, 1, invoke, {method: "high"})
                self.assertEqual(len(calls), 6)
                self.assertEqual(result.candidate_scores["candidate-1"], 0.9)
                self.assertIsNone(result.candidate_answers["candidate-1"])
                self.assertEqual(result.selected_candidate_id, "candidate-2")
                self.assertEqual(result.selected_answer_normalized, "41")
                self.assertEqual(result.parse_status, "valid")

    def test_all_unparseable_candidates_are_scored_but_no_answer_is_selected(self):
        for method in ("outcome_verifier", "step_verifier"):
            with self.subTest(method=method):
                invoke, calls = self.recording_invoke(answers={f"candidate-{i}": "unparseable" for i in range(1, 4)})
                result = execute_strategy(self.question, method, 1, invoke, {method: "high"})
                self.assertEqual(len(calls), 6)
                self.assertEqual(len(result.candidate_scores), 3)
                self.assertTrue(all(score is not None for score in result.candidate_scores.values()))
                self.assertEqual(result.failure_category, "no_valid_candidates")
                self.assertEqual(result.parse_status, "invalid")
                self.assertIsNone(result.selected_answer_normalized)

    def test_equal_verifier_scores_tie_break_by_candidate_id(self):
        invoke, _ = self.recording_invoke(
            answers={"candidate-1": "42", "candidate-2": "41", "candidate-3": "40"},
            scores={f"candidate-{i}": 0.8 for i in range(1, 4)},
        )
        result = execute_strategy(self.question, "outcome_verifier", 1, invoke, {"outcome_verifier": "high"})
        self.assertEqual(result.selected_candidate_id, "candidate-1")
        self.assertEqual(result.selected_answer_normalized, "42")
        self.assertIsNone(result.failure_category)

    def test_direct_and_majority_report_parse_failure_without_verifier_data(self):
        for method, expected in (("direct_low", "parse_failure"), ("self_consistency_3", "no_valid_candidates")):
            with self.subTest(method=method):
                invoke, _ = self.recording_invoke(solver_finishes={f"candidate-{i}": "length" for i in range(1, 4)})
                result = execute_strategy(self.question, method, 1, invoke, {method: "low"})
                self.assertEqual(result.failure_category, expected)
                self.assertEqual(result.parse_status, "invalid")
                self.assertEqual(result.candidate_scores, {})
                self.assertEqual(result.verifier_details, {})

    def test_invalid_counts_and_methods_fail_before_invocation(self):
        invoke, calls = self.recording_invoke()
        for count in (0, -1, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                execute_strategy(self.question, "self_consistency_3", 1, invoke, {}, candidate_count=count)
        for concurrency in (0, -1, True):
            with self.subTest(concurrency=concurrency), self.assertRaises(ValueError):
                execute_strategy(self.question, "self_consistency_3", 1, invoke, {}, max_concurrency=concurrency)
        with self.assertRaises(ValueError):
            execute_strategy(self.question, "matrix-condition-label", 1, invoke, {})
        self.assertEqual(calls, [])


class FakeVerifierTests(unittest.TestCase):
    def test_fake_client_retains_solver_fixtures_and_scores_each_candidate(self):
        client = FakeClient(SimpleNamespace(root=Path(__file__).resolve().parents[2], api={"model": "mock"}))
        statement = "dev-q01: Solve x + 8 = 50."
        candidates = []
        for index, answer in enumerate(("42", "41", "42"), 1):
            candidate_id = f"candidate-{index}"
            response = client.complete(prompt=render_solver(statement)[2], question_id="dev-q01", candidate_id=candidate_id)
            parsed = parse_answer(response.visible_text, finish_reason=response.finish_reason)
            self.assertEqual(parsed.normalized_answer, answer)
            self.assertEqual(response.usage, {"prompt_tokens": 12, "completion_tokens": 8})
            candidates.append({"candidate_id": candidate_id, "raw_answer": parsed.raw_answer, "text": response.visible_text})
        for step in (False, True):
            scores = []
            for candidate in candidates:
                prompt = render_candidate_verifier(statement, candidate, step)[2]
                args = {"prompt": prompt, "question_id": "dev-q01", "role": "verifier", "candidate_id": candidate["candidate_id"]}
                response = client.complete(**args)
                self.assertEqual(response.visible_text, client.complete(**args).visible_text)
                score, details, failure = parse_verifier_score(response.visible_text, step, response.finish_reason)
                self.assertIsNone(failure)
                self.assertIn(candidate["candidate_id"], details["reason"])
                if step:
                    self.assertTrue(details["steps"])
                scores.append(score)
            self.assertGreater(scores[0], scores[1])
            self.assertGreater(scores[1], scores[2])
        legacy_prompt = render_verifier(statement, candidates, False)[2]
        legacy = client.complete(prompt=legacy_prompt, question_id="dev-q01", role="verifier", candidate_id="verifier")
        self.assertIn("SELECTED_CANDIDATE: candidate-1", legacy.visible_text)


if __name__ == "__main__":
    unittest.main()
