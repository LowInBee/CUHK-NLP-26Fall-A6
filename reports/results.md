# A6 Experiment Results

Generated from the original API logs; no API calls are made by this script.
Costs are conservative estimates using the frozen peak-price snapshot, not provider-confirmed deductions. Shared candidates are billed once in the project ledger and included in each complete method's comparison cost.

Runtime: Python 3.12.0; openai 3.49.0; matplotlib 3.11.2; math-verify 0.9.0; sympy 1.14.0.

Run IDs use the America/Los_Angeles calendar date; request timestamps are UTC.

## pilot-20261113-real

- Status: completed; finished trials: 30/30.
- Questions: 6; repetitions: 1; actual logged attempts: 42.
- Unique-call cost estimate: CNY 0.452626; output tokens: 53,451.
- Finish reasons (actual calls): {"stop": 42}.
- Solver-call parse/finish failures: 0/30. Method parse-failure rates below refer to the selected trial answer.
- Non-successful call records: 0. No terminal response was retried.

| Call | Question | Method | Rep. | Candidate | Finish | Output tokens | Seconds | CNY |
|---|---|---|---:|---|---|---:|---:|---:|
| none | | | | | | | | |

No solver call reached the provider's natural output limit.
- Fingerprints: bc19ba97cbe016479903222bb1578db6.
- Confidence intervals: 10,000 question-cluster bootstrap samples, seed 20261112.

### math500

| Method | Accuracy | 95% CI | CNY/problem | P50 s | P95 s | Parse failure | Repetition accuracy |
|---|---:|---|---:|---:|---:|---:|---|
| direct_high | 100.0% | [100.0%, 100.0%] | 0.014279 | 6.98 | 17.10 | 0.0% | 1: 100.0% |
| direct_low | 100.0% | [100.0%, 100.0%] | 0.007242 | 4.38 | 8.68 | 0.0% | 1: 100.0% |
| outcome_verifier | 100.0% | [100.0%, 100.0%] | 0.045728 | 13.33 | 28.02 | 0.0% | 1: 100.0% |
| self_consistency_3 | 100.0% | [100.0%, 100.0%] | 0.041053 | 8.93 | 24.09 | 0.0% | 1: 100.0% |
| step_verifier | 100.0% | [100.0%, 100.0%] | 0.049241 | 11.73 | 32.04 | 0.0% | 1: 100.0% |

Cost-accuracy frontier (point estimates): direct_low.

Candidate pools with distinct normalized answers: 0/6.

Failure categories: none.

| Method | Accuracy difference vs Direct-Low | Paired 95% CI | All repetitions correct (questions) |
|---|---:|---|---:|
| direct_high | +0.0% | [+0.0%, +0.0%] | 6/6 |
| direct_low | +0.0% | [+0.0%, +0.0%] | 6/6 |
| outcome_verifier | +0.0% | [+0.0%, +0.0%] | 6/6 |
| self_consistency_3 | +0.0% | [+0.0%, +0.0%] | 6/6 |
| step_verifier | +0.0% | [+0.0%, +0.0%] | 6/6 |

![Cost and accuracy](../artifacts/runs/pilot-20261113-real/plots/cost_accuracy.png)

![Latency and accuracy](../artifacts/runs/pilot-20261113-real/plots/latency_accuracy.png)

## main-20261113-real

- Status: completed; finished trials: 600/600.
- Questions: 40; repetitions: 3; actual logged attempts: 840.
- Unique-call cost estimate: CNY 33.228729; output tokens: 4,094,577.
- Finish reasons (actual calls): {"length": 6, "stop": 834}.
- Solver-call parse/finish failures: 6/600. Method parse-failure rates below refer to the selected trial answer.
- Non-successful call records: 6. No terminal response was retried.

| Call | Question | Method | Rep. | Candidate | Finish | Output tokens | Seconds | CNY |
|---|---|---|---:|---|---|---:|---:|---:|
| `call-805e0902b2e8423ba500eb61e5a29ac0` | `aimo3-ref-641659` | self_consistency_3 | 1 | candidate-1 | length | 65536 | 350.94 | 0.525106 |
| `call-ddbcbce46866408b88bc7b529c05cb8a` | `aimo3-ref-641659` | self_consistency_3 | 2 | candidate-3 | length | 65536 | 383.73 | 0.524604 |
| `call-7180464f71fa47c386fc8d52a06707b7` | `aimo3-ref-a295e9` | direct_high | 1 | candidate-1 | length | 65536 | 416.83 | 0.524538 |
| `call-e50bc6c1ec8341f4b501cf237b6a0550` | `aimo3-ref-a295e9` | self_consistency_3 | 1 | candidate-2 | length | 65536 | 425.89 | 0.524542 |
| `call-1090c8d8d55145d8b66e94f52b5632be` | `aimo3-ref-a295e9` | self_consistency_3 | 1 | candidate-1 | length | 65536 | 426.69 | 0.524542 |
| `call-f100777b060447d3a7ae84365a8c0904` | `aimo3-ref-a295e9` | self_consistency_3 | 2 | candidate-3 | length | 65536 | 421.11 | 0.524542 |

All 6 `finish_reason=length` responses reached the provider's natural output limit. No client output-token cap was sent, and no truncated response was regenerated.
- Fingerprints: bc19ba97cbe016479903222bb1578db6.
- Confidence intervals: 10,000 question-cluster bootstrap samples, seed 20261112.

### aimo3_reference

| Method | Accuracy | 95% CI | CNY/problem | P50 s | P95 s | Parse failure | Repetition accuracy |
|---|---:|---|---:|---:|---:|---:|---|
| direct_high | 96.7% | [90.0%, 100.0%] | 0.177570 | 102.69 | 329.66 | 3.3% | 1: 90.0%, 2: 100.0%, 3: 100.0% |
| direct_low | 100.0% | [100.0%, 100.0%] | 0.115440 | 67.04 | 212.91 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |
| outcome_verifier | 100.0% | [100.0%, 100.0%] | 0.596916 | 113.09 | 429.79 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |
| self_consistency_3 | 100.0% | [100.0%, 100.0%] | 0.581160 | 110.59 | 414.57 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |
| step_verifier | 100.0% | [100.0%, 100.0%] | 0.645295 | 164.45 | 453.74 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |

Cost-accuracy frontier (point estimates): direct_low.

Candidate pools with distinct normalized answers: 0/30.

Failure categories: parse_failure=1.

| Method | Accuracy difference vs Direct-Low | Paired 95% CI | All repetitions correct (questions) |
|---|---:|---|---:|
| direct_high | -3.3% | [-10.0%, +0.0%] | 9/10 |
| direct_low | +0.0% | [+0.0%, +0.0%] | 10/10 |
| outcome_verifier | +0.0% | [+0.0%, +0.0%] | 10/10 |
| self_consistency_3 | +0.0% | [+0.0%, +0.0%] | 10/10 |
| step_verifier | +0.0% | [+0.0%, +0.0%] | 10/10 |

| Question | Method | Repetition | Selected answer | Failure |
|---|---|---:|---|---|
| aimo3-ref-a295e9 | direct_high | 1 | `` | parse_failure |

### math500

| Method | Accuracy | 95% CI | CNY/problem | P50 s | P95 s | Parse failure | Repetition accuracy |
|---|---:|---|---:|---:|---:|---:|---|
| direct_high | 100.0% | [100.0%, 100.0%] | 0.009400 | 3.44 | 17.97 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |
| direct_low | 98.9% | [96.7%, 100.0%] | 0.006177 | 2.64 | 9.64 | 0.0% | 1: 100.0%, 2: 96.7%, 3: 100.0% |
| outcome_verifier | 100.0% | [100.0%, 100.0%] | 0.028649 | 6.08 | 41.34 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |
| self_consistency_3 | 100.0% | [100.0%, 100.0%] | 0.024242 | 3.92 | 23.43 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |
| step_verifier | 100.0% | [100.0%, 100.0%] | 0.031205 | 6.98 | 30.76 | 0.0% | 1: 100.0%, 2: 100.0%, 3: 100.0% |

Cost-accuracy frontier (point estimates): direct_high, direct_low.

Candidate pools with distinct normalized answers: 1/90.

Failure categories: incorrect_reasoning=1.

| Method | Accuracy difference vs Direct-Low | Paired 95% CI | All repetitions correct (questions) |
|---|---:|---|---:|
| direct_high | +1.1% | [+0.0%, +3.3%] | 30/30 |
| direct_low | +0.0% | [+0.0%, +0.0%] | 29/30 |
| outcome_verifier | +1.1% | [+0.0%, +3.3%] | 30/30 |
| self_consistency_3 | +1.1% | [+0.0%, +3.3%] | 30/30 |
| step_verifier | +1.1% | [+0.0%, +3.3%] | 30/30 |

| Question | Method | Repetition | Selected answer | Failure |
|---|---|---:|---|---|
| math500-014 | direct_low | 2 | `\(192\pi\sqrt3\)` | incorrect_reasoning |

![Cost and accuracy](../artifacts/runs/main-20261113-real/plots/cost_accuracy.png)

![Latency and accuracy](../artifacts/runs/main-20261113-real/plots/latency_accuracy.png)

## Scope and Limitations

Total estimated unique-call spend across these runs: CNY 33.681355.

MATH-500 and AIMO reference results are reported separately. Pilot items are reused in the main frozen set and are not independent evidence. Public problems may have appeared in model training. The API model is a mutable alias; response fingerprints are preserved. Same-model prompt verifiers are not trained process/outcome reward models.
An all-correct subset produces a degenerate empirical bootstrap interval; it does not establish perfect accuracy on unseen problems.

The accompanying review_sample.csv selects 20% of question IDs per dataset, retaining all repetitions and methods. Blank review fields indicate that human review is pending.

This report is an execution summary, not a completed course paper or poster. Generative AI assisted implementation, execution, and report assembly; results are computed from logged responses rather than invented.

## Provider Balance Cross-Check

- Account balance before: CNY 92.14; after: CNY 75.30.
- Observed net balance decrease: CNY 16.84.
- Main plus pilot conservative peak-price estimate: CNY 33.681355.
- Corresponding weekend off-peak estimate at half the verified peak rates: CNY 16.8406774.
- The observed balance change is consistent with the weekend-rate estimate. It is a balance delta, not an itemized provider invoice; unrelated account usage cannot be ruled out.
