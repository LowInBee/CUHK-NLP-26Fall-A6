import unittest

from a6_scaling.parsing import parse_answer
from a6_scaling.schemas import Question
from a6_scaling.scoring import score_answer


class ScoringTests(unittest.TestCase):
    def test_integer_exact_match_and_invalid_is_wrong(self):
        question = Question("aimo3", "q1", "", "42")
        self.assertTrue(score_answer(question, parse_answer("FINAL_ANSWER: 42")))
        self.assertFalse(score_answer(question, parse_answer("unclear")))

    def test_numeric_fraction_equivalence(self):
        question = Question("math500", "q2", "", "0.5", answer_type="math")
        self.assertTrue(score_answer(question, parse_answer("FINAL_ANSWER: 1/2", "math")))

    def test_math_verify_equivalence_fixtures(self):
        question = Question("math500", "q3", "", "2/6", answer_type="math")
        self.assertTrue(score_answer(question, parse_answer("FINAL_ANSWER: 1/3", "math")))
        self.assertFalse(score_answer(question, parse_answer("FINAL_ANSWER: 2/3", "math")))


if __name__ == "__main__":
    unittest.main()
