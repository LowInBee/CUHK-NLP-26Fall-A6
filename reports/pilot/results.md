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

![Cost and accuracy](../../artifacts/runs/pilot-20261113-real/plots/cost_accuracy.png)

![Latency and accuracy](../../artifacts/runs/pilot-20261113-real/plots/latency_accuracy.png)

## Scope and Limitations

Total estimated unique-call spend across these runs: CNY 0.452626.

MATH-500 and AIMO reference results are reported separately. Pilot items are reused in the main frozen set and are not independent evidence. Public problems may have appeared in model training. The API model is a mutable alias; response fingerprints are preserved. Same-model prompt verifiers are not trained process/outcome reward models.
An all-correct subset produces a degenerate empirical bootstrap interval; it does not establish perfect accuracy on unseen problems.

The accompanying review_sample.csv selects 20% of question IDs per dataset, retaining all repetitions and methods. Blank review fields indicate that human review is pending.

This report is an execution summary, not a completed course paper or poster. Generative AI assisted implementation, execution, and report assembly; results are computed from logged responses rather than invented.
