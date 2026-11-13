import unittest

from a6_scaling.parsing import parse_answer


class ParsingTests(unittest.TestCase):
    def test_labeled_answer_and_bounded_fallback(self):
        self.assertEqual(parse_answer("Work shown.\nFINAL_ANSWER: 0042").normalized_answer, "42")
        self.assertEqual(parse_answer("The answer is 42").normalized_answer, "42")

    def test_missing_multiple_and_truncated_answers_are_invalid(self):
        self.assertEqual(parse_answer("No answer here").parse_status, "invalid")
        self.assertEqual(parse_answer("FINAL_ANSWER: 1\nFINAL_ANSWER: 2").parse_status, "invalid")
        self.assertEqual(parse_answer("FINAL_ANSWER: 42", finish_reason="length").parse_status, "invalid")

    def test_math_fraction(self):
        self.assertEqual(parse_answer("FINAL_ANSWER: 1/2", "math").normalized_answer, "1/2")

    def test_math_tuple_and_set_commas_are_valid_but_top_level_lists_are_not(self):
        self.assertEqual(
            parse_answer(r"FINAL_ANSWER: (-\sqrt{3}, \sqrt{3})", "math").parse_status,
            "valid",
        )
        self.assertEqual(parse_answer(r"FINAL_ANSWER: \{1, 2\}", "math").parse_status, "valid")
        self.assertEqual(parse_answer("FINAL_ANSWER: 1, 2", "math").parse_status, "invalid")


if __name__ == "__main__":
    unittest.main()
