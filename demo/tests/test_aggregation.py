import unittest

from a6_scaling.aggregation import choose_verifier_candidate, majority_vote


class AggregationTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
