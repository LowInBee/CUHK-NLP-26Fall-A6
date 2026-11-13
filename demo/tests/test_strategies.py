import unittest

from a6_scaling.schemas import Question
from a6_scaling.strategies import execute_strategy


class StrategyTests(unittest.TestCase):
    def test_configured_effort_is_used_for_solver_and_verifier_calls(self):
        efforts = []

        def invoke(prompt, role, candidate_id, effort, prompt_version, prompt_sha):
            efforts.append(effort)
            return {
                "call_id": f"call-{len(efforts)}",
                "text": (
                    "SELECTED_CANDIDATE: candidate-1\nCONFIDENCE: 0.9\nCRITERION: mock"
                    if role == "verifier"
                    else "FINAL_ANSWER: 42"
                ),
                "raw_answer": "42" if role == "solver" else "",
                "normalized_answer": "42" if role == "solver" else None,
                "parse_status": "valid" if role == "solver" else "not_applicable",
                "input_tokens": 1,
                "output_tokens": 1,
                "total_cost_cny": "0",
            }

        execute_strategy(
            Question("demo", "q1", "What is 6 times 7?", "42"),
            "outcome_verifier",
            1,
            invoke,
            {"outcome_verifier": "low"},
        )
        self.assertEqual(efforts, ["low", "low", "low", "low"])


if __name__ == "__main__":
    unittest.main()
