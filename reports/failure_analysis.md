# Observed Failure Analysis

## Incorrect Quadratic Expansion

- Run: `main-20261113-real`
- Dataset/question: `math500` / `math500-014`
- Condition/repetition: `direct_low` / `2`
- Call ID: `call-3eefbc2b4e3549e78ffb613208a98fa8`
- Finish reason: `stop`
- Parse status: `valid`
- Model answer: `192\pi\sqrt3`
- Frozen reference answer: `288\pi`
- Classification: incorrect mathematical reasoning, rather than a parsing failure.

The problem asks for the volume enclosed by the surface on which the sum of
the squared distances to three planes is 36:

```text
x - z = 0
x - 2y + z = 0
x + y + z = 0
```

The unit normal vectors are
`(1, 0, -1)/sqrt(2)`, `(1, -2, 1)/sqrt(6)`, and
`(1, 1, 1)/sqrt(3)`. They are mutually orthogonal, so the sum of squared
distances is exactly `x^2 + y^2 + z^2`. The surface is a sphere of radius 6,
with volume `(4/3) * pi * 6^3 = 288*pi`.

The visible response correctly wrote the individual squared-distance
expressions, but then incorrectly simplified their sum to
`x^2 + y^2 + z^2 - x*z`. It consequently treated the surface as an ellipsoid.
The cross terms actually cancel.

The original response is preserved in
[api_calls.jsonl](../artifacts/runs/main-20261113-real/api_calls.jsonl).
No replacement call was made for this wrong answer. The frozen evaluator
correctly counts the trial as wrong. This case was inspected after the
experiment had started and was not used to alter the frozen prompts.

The generated [results.md](results.md) contains the complete failure table
and separate per-dataset results after the full run finishes.

## Natural Server Output Limit

The following six solver calls were truncated at the server's natural output
limit. No client `max_tokens` field was sent. Each full output-token charge is
included in the API-call ledger. The two `aimo3-ref-641659` candidates and the
`aimo3-ref-a295e9` self-consistency candidates with other valid answers did
not cause their aggregated/verifier trial to fail.

| Question | Method | Repetition | Candidate | Seconds | Output tokens | CNY |
|---|---|---:|---|---:|---:|---:|
| `aimo3-ref-641659` | `self_consistency_3` | 1 | `candidate-1` | 350.94 | 65,536 | 0.525106 |
| `aimo3-ref-641659` | `self_consistency_3` | 2 | `candidate-3` | 383.73 | 65,536 | 0.524604 |
| `aimo3-ref-a295e9` | `direct_high` | 1 | `candidate-1` | 416.83 | 65,536 | 0.524538 |
| `aimo3-ref-a295e9` | `self_consistency_3` | 1 | `candidate-2` | 425.89 | 65,536 | 0.524542 |
| `aimo3-ref-a295e9` | `self_consistency_3` | 1 | `candidate-1` | 426.69 | 65,536 | 0.524542 |
| `aimo3-ref-a295e9` | `self_consistency_3` | 2 | `candidate-3` | 421.11 | 65,536 | 0.524542 |

- Dataset/question: `aimo3_reference` / `aimo3-ref-641659`
- Condition/repetition/candidate: `self_consistency_3` / `1` / `candidate-1`
- Call ID: `call-805e0902b2e8423ba500eb61e5a29ac0`
- Finish reason: `length`
- Output tokens: `65536`
- Request latency: approximately `350.94` seconds
- Conservative peak-price cost: CNY `0.525106`

This call reached the server's default output limit. The client did not send
`max_tokens`, truncate the response, or regenerate the candidate. Its answer
was marked invalid, and its entire recorded token cost remained in the ledger.

Candidates 2 and 3 completed normally and both answered `57447`. The voting
method and outcome verifier selected candidate 2; the step verifier selected
candidate 3. All three resulting method trials were therefore correct despite
the failed individual candidate.

Call-level truncation counts and trial-level selected-answer parse failures
are reported separately. Treating this as three failed method trials, or
silently dropping its cost, would misrepresent the experiment.

## Natural Server Output Limit on Direct-High

- Dataset/question: `aimo3_reference` / `aimo3-ref-a295e9`
- Condition/repetition: `direct_high` / `1`
- Call ID: `call-7180464f71fa47c386fc8d52a06707b7`
- Finish reason: `length`
- Output tokens: `65536`
- Conservative peak-price cost: CNY `0.524538`
- Selected answer: none; the visible answer was empty and the trial was counted
  as a parse failure and wrong.
- Frozen reference answer: `520`

The solver response exhausted the server's default output allowance before a
visible answer was returned. No request limit was supplied, and no retry
occurred. Its full recorded cost remains in the ledger. This method trial is a
genuine failure; it must not be merged with a separate verifier run's
successful selection of a reusable candidate for the same question and
repetition.
