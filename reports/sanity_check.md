# Sanity Check — 2026-11-16

Pre-rerun audit of the pilot-20261113-real and main-20261113-real runs.
Four checks were performed: verifier triggering logic, sampling independence,
manual grading audit, and benchmark leakage hypothesis.

---

## 1. Verifier Triggering Logic

**Verdict: mechanically correct; semantically vacuous given the dataset.**

Both `outcome_verifier` and `step_verifier` always fire — there is no
short-circuit on candidate agreement. For every trial,
`execute_strategy` (strategies.py:100–121) unconditionally calls the verifier
and routes its output through `choose_verifier_candidate`. The verifier prompt
(`outcome_verifier_v1`, `step_verifier_v1`) explicitly states
*"without using a reference answer"*; the ground-truth answer is not in scope.

The design difference between the two verifiers is intentional and correct:
- `outcome_verifier` sees only each candidate's raw final answer.
- `step_verifier` sees each candidate's full visible reasoning text plus the
  final answer.

**Where the concern is confirmed:** When all three candidates return the same
normalized answer — which happened in 89/90 MATH-500 trials and 30/30 AIMO
trials — the verifier is choosing among identical options. The API call fires,
costs money, and returns a valid `SELECTED_CANDIDATE` line; but the selection
carries zero information. The methods work correctly as implemented; the
experimental question they were meant to answer (which of several divergent
candidates is best?) was never triggered.

---

## 2. Sampling Independence

**Verdict: candidates are genuinely independent; the identical-answer pools are
a model-capability effect, not a sampling defect.**

Checked against the 120 `self_consistency_3` solver-call groups in
`artifacts/runs/main-20261113-real/api_calls.jsonl`:

| Check | Result |
|---|---|
| Groups with identical response_id across all 3 candidates | 0 / 120 |
| Groups with identical output-token count across all 3 candidates | 0 / 120 |
| Solver calls with prompt-cache hits (rep 1) | avg 3 cached input tokens |
| Solver calls with prompt-cache hits (reps 2–3) | avg 32 cached input tokens |

Each candidate is a separate network call with a distinct response object.
The partial cache hit on reps 2–3 is input-prompt KV cache (the question text);
the generated response is not reused.

No explicit `temperature` parameter is sent in `client.py:DeepSeekClient.complete`.
With `thinking: enabled` and `reasoning_effort: high`, DeepSeek R1 uses its
default sampling; the diverse output-token counts confirm stochastic sampling
is active. The model simply reaches the same correct answer through different
reasoning paths because the problems are within its reliable capability range.

**Implication for the new run:** Explicitly setting `temperature` (e.g., 0.6)
in the new config is good defensive practice, but it was not the cause of the
identical pools in this run.

---

## 3. Manual Grading Audit

**Verdict: grading is correct; review-sample stride missed the only wrong trial.**

19 trials audited from `reports/review_sample.csv` by cross-referencing the
frozen answer files. Seven apparent string mismatches were all mathematically
equivalent representations:

| Model answer | Frozen answer | Equivalent |
|---|---|---|
| `[-2,7]` | `x \in [-2,7]` | Yes — same interval |
| `11/2` | `\frac{11}{2}` | Yes |
| `3840/289` | `\frac{3840}{289}` | Yes |

All seven were reported `is_correct=True` by the harness. The `math-verify`
evaluator handles these normalizations correctly.

The full `trials.csv` records exactly two wrong trials (confirmed correct in
the full results.md). The review sample was generated with a fixed stride
(every 5th question ID), so `math500-014` — the only wrong MATH-500 trial —
was not included in the sample. This is a limitation of fixed-stride sampling:
it cannot guarantee coverage of rare failures. Future review samples should
use stratified sampling that explicitly retains all incorrect trials.

---

## 4. Benchmark Leakage Hypothesis

**Verdict: plausible; not established; cannot be ruled out from these logs.**

Saturation alone does not prove contamination. Evidence consistent with
genuine reasoning (not memorisation):

- Output token counts vary widely across candidates on the same problem
  (e.g., 12 k vs 31 k tokens on the same AIMO problem), suggesting different
  exploratory paths rather than recited answers.
- The model produced a genuinely wrong answer on `math500-014` via a specific
  algebraic error (incorrect cross-term cancellation), consistent with live
  reasoning.
- AIMO reference problems are from a 2024–2026 GitHub mirror, possibly
  post-dating some training cut-offs.

Evidence consistent with memorisation:

- MATH-500 is a widely-cited public benchmark, extensively represented in
  LLM training corpora.
- 100% accuracy on L4–L5 problems is high even for frontier reasoning models
  on a genuinely unseen set.

**Recommended diagnostic (not needed to unblock re-run):** Re-run a small
subset (5–10 problems) with minor numerical or surface perturbations (change
one coefficient, swap variable names). A drop in accuracy on perturbed variants
while maintaining accuracy on originals is evidence of answer memorisation.
This is optional and does not block the redesigned experiment.

---

## 5. What the Existing Results DO Establish

The runs are methodologically sound (append-only logs, frozen hashes,
bootstrap CIs, budget controls, no ground-truth leak to verifiers). The
negative finding — that test-time scaling methods are indistinguishable when
the base model already achieves ceiling accuracy — is a valid experimental
result. It documents the regime in which these techniques add no marginal value,
and it is reproducible.

This becomes Option C in the redesigned paper: a brief case-study section
showing the ceiling regime, using the existing logs without any additional API
calls.

---

## 6. Issues to Fix Before the Next Run

| Issue | Fix |
|---|---|
| No explicit `temperature` in solver calls | Add `temperature = 0.6` to `[api]` in new TOML configs; pass it in `DeepSeekClient.complete` |
| Fixed-stride review sample can miss rare failures | Switch to stratified sampling: take every 5th QID but always retain trials where `is_correct=False` |
| `outcome_verifier` sees only final answers | Acceptable as designed; document clearly in paper that outcome_verifier is a *final-answer* ranker |
| Identical candidate pools produce vacuous verifier calls | Resolved by harder dataset; no code change needed |

---

## Next Steps (Proposed Experiment Redesign)

See `reports/rerun_plan.md` for the full A/B/C design.
