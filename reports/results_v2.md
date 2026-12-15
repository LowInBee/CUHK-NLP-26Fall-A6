# A6 Test-Time Scaling Study — Redesigned Results & Audit Summary (Options A + B + C)

This report consolidates all four completed evaluation stages (plus the aborted high-verifier-cost probe, transparently accounted for in the budget ledger) conducted under Track A6 (*Test-Time Scaling: the quality–latency–cost frontier*). All headline metrics and plots are computed deterministically from append-only `api_calls.jsonl` logs without any API calls.

## One-Command Reproduction of Headline Results

Recompute all headline tables, `metrics.json`, `summary.csv`, `trials.csv`, and all three frontier/pass@k plots (`cost_accuracy.png`, `latency_accuracy.png`, `pass_at_k.png`) offline from the frozen logs (no API key or network access required):

```powershell
$env:PYTHONPATH = (Resolve-Path "src").Path
.\.venv\Scripts\python.exe -m a6_scaling.cli reproduce --run-dir artifacts/runs/main-hmmt2026-v2-20261214 --output artifacts/repro/main-hmmt2026-v2-check
```

Verified exact parity (`orig_metrics == replayed_metrics`) in `artifacts/repro/main-hmmt2026-v2-20261214-verified`.

---

## 1. Option B (Main Experiment): Two-Axis Frontier on HMMT Feb 2026

- **Run ID:** `main-hmmt2026-v2-20261214`
- **Dataset:** 10 frozen hard problems from public [`MathArena/hmmt_feb_2026`](https://huggingface.co/datasets/MathArena/hmmt_feb_2026) (`hmmt2026-07, 09, 10, 16, 19, 20, 27, 29, 30, 33`), strictly disjoint from the 6-problem prescreen split.
- **Protocol:** Protocol v2 (`candidate_policy = shared_per_effort_seed`, `verifier_policy = independent_per_candidate`). Each `(question, solver_effort, repetition)` generates $k=3$ independent solver calls; `none` (majority vote), `outcome` (per-candidate final-answer JSON scorer, no ground truth), and `step` (per-candidate visible-trace JSON scorer, no ground truth) evaluate that shared candidate pool.
- **Design:** `solver_efforts = ["none", "low", "high"]` $\times$ `verifier_strengths = ["none", "outcome", "step"]` $\times$ `2 independent repetitions` $\times$ $k=3$ candidates = **180 completed trials** (181 solver attempts incl. 1 transient connection error cleanly retried + 360 independent verifier calls; `verifier_effort = "none"`).
- **Candidate pool diversity (distinct normalized answers):**
  - `none` (thinking disabled): **18 / 20 pools** (90.0%)
  - `low` (low thinking): **6 / 20 pools** (30.0%)
  - `high` (high thinking): **6 / 20 pools** (30.0%)
- **FX conversion:** `1 CNY = 0.1491 USD` (`fx_date = 2026-12-13`, PBOC USD/CNY central parity `6.7057`). Conservative peak pricing (`2 / 0.04 / 8 CNY` per 1M uncached-in / cached-in / out tokens).

| Condition | Selected Acc | 95% CI | Oracle pass@1 | pass@2 | pass@3 | Rep 1 / Rep 2 | Out Tok/Q | CNY/Q | USD/Q | CNY/Correct | USD/Correct | P50 s | P95 s | Pareto |
|---|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| `none__none` | 15.0% | [0.0%, 35.0%] | 13.3% | 23.3% | 30.0% | 20% / 10% | 10,659 | 0.0861 | \$0.0128 | 0.5739 | \$0.0856 | 17.6 | 24.0 | **Yes** |
| `none__outcome` | 15.0% | [0.0%, 40.0%] | 13.3% | 23.3% | 30.0% | 20% / 10% | 10,830 | 0.0886 | \$0.0132 | 0.5906 | \$0.0881 | 20.8 | 26.8 | No |
| `none__step` | **20.0%** | [0.0%, 50.0%] | 13.3% | 23.3% | 30.0% | 20% / 20% | 12,114 | 0.1203 | \$0.0179 | 0.6013 | \$0.0896 | 25.3 | 34.7 | **Yes** |
| `low__none` | **90.0%** | [70.0%, 100.0%] | 90.0% | 90.0% | 90.0% | 90% / 90% | 34,200 | 0.2746 | \$0.0409 | **0.3051** | **\$0.0455** | 67.5 | 151.6 | **Yes** |
| `low__outcome` | 90.0% | [70.0%, 100.0%] | 90.0% | 90.0% | 90.0% | 90% / 90% | 34,405 | 0.2773 | \$0.0413 | 0.3081 | \$0.0459 | 70.9 | 154.6 | No |
| `low__step` | 85.0% | [60.0%, 100.0%] | 90.0% | 90.0% | 90.0% | 90% / 80% | 35,556 | 0.2900 | \$0.0432 | 0.3411 | \$0.0509 | 75.3 | 158.9 | No |
| `high__none` | **95.0%** | [85.0%, 100.0%] | 90.0% | 93.3% | 95.0% | 90% / 100% | 45,308 | 0.3634 | \$0.0542 | 0.3825 | \$0.0570 | 89.6 | 180.3 | **Yes** |
| `high__outcome` | 95.0% | [85.0%, 100.0%] | 90.0% | 93.3% | 95.0% | 90% / 100% | 45,561 | 0.3666 | \$0.0547 | 0.3859 | \$0.0575 | 92.5 | 183.4 | No |
| `high__step` | 95.0% | [85.0%, 100.0%] | 90.0% | 93.3% | 95.0% | 90% / 100% | 46,751 | 0.3798 | \$0.0566 | 0.3998 | \$0.0596 | 98.2 | 186.9 | No |

### Key Scientific Findings
1. **Thinking steps dominate verifier strength:** Turning on `low` thinking jumps accuracy from **15.0% → 90.0%** (+75.0pp) while **halving cost per correct answer** (\$0.0856 → **\$0.0455/correct**). Moving `low → high` adds +5.0pp (90.0% → 95.0%) at +32% cost and +22s P50 latency.
2. **Step verification helps specifically in the high-diversity weak-reasoning regime:** Under `none` thinking (18/20 diverse pools; `pass@1 = 13.3% → pass@3 = 30.0%`), `none__step` reaches **20.0%**, beating both majority voting (`15.0%`) and `none__outcome` (`15.0%`) and landing on the cost–accuracy Pareto frontier. For example, on `hmmt2026-19` (`r2`, candidates `500 / 499 / 518`), both verifiers beat majority tie-breaking; on `hmmt2026-30` (`r2`, candidates `\frac{2\sqrt{435}}{3} / 10 / 20`), `step` picked the right derivation while `outcome` misselected `20`.
3. **Weak non-thinking verifiers add cost/fragility once the solver is strong:** Under `low` and `high` thinking, a single JSON format failure (`invalid_verifier_output` on `hmmt2026-27 low r2`) dropped `low__step` from 90% to 85%. Meanwhile, our aborted probe `main-hmmt2026-20261213` showed that enabling `low` thinking inside the verifier makes it re-solve olympiad problems from scratch (up to 22,448 output tokens / ¥0.18 per single verifier call), making reasoning-heavy verifiers cost-prohibitive relative to simply allocating those tokens to the solver.

### Plots
- ![Cost vs Accuracy](../artifacts/runs/main-hmmt2026-v2-20261214/plots/cost_accuracy.png)
- ![Latency vs Accuracy](../artifacts/runs/main-hmmt2026-v2-20261214/plots/latency_accuracy.png)
- ![Oracle pass@k](../artifacts/runs/main-hmmt2026-v2-20261214/plots/pass_at_k.png)

---

## 2. Difficulty Pre-screen (Disjoint Dev Split)

- **Run ID:** `prescreen-hmmt2026-20261213` (6 disjoint HMMT Feb 2026 problems: `#05, #08, #15, #18, #25, #28`, 2 repetitions, $k=1$, cost **CNY 2.65**).
- **Results:** `none` = **25.0%** (CNY 0.029/Q, P50 16.6s) | `low` = **100.0%** (CNY 0.071/Q, P50 43.8s) | `high` = **91.7%** (CNY 0.120/Q, P50 50.2s).
- **Value of pre-screen:** Confirmed that HMMT Feb 2026 escapes the saturation floor/ceiling across thinking tiers and caught Unicode square-root (`√69`) and markdown bold (`**450**`) parsing edge cases prior to the main run.

---

## 3. Option A (Diagnostic Control): Thinking-Disabled Mode on MATH-500 Level 5

- **Run ID:** `control-math500-nonthinking-20261213` (10 MATH-500 Level 5 problems from the original set, `thinking: disabled`, `temperature = 0.7`, `k=3`, 2 repetitions, cost **CNY 0.86**).
- **Results:**
  - `none__none`: **100.0%** (`pass@1 = 98.3%`, `pass@2/3 = 100.0%`, 0/20 diverse pools, CNY 0.0237/Q)
  - `none__outcome`: **90.0%** (2 `invalid_verifier_output` JSON format failures, CNY 0.0266/Q)
  - `none__step`: **95.0%** (1 truncated JSON `invalid_verifier_output`, CNY 0.0401/Q)
- **Takeaway:** Even with thinking completely disabled (`reasoning_tokens = 0`) and `temperature = 0.7`, `deepseek-flash` still saturates MATH-500 Level 5 (98.3% `pass@1`), whereas the identical non-thinking model scores only **13.3%–25.0%** on fresh 2026 HMMT problems. This isolates dataset difficulty/freshness (and highlights contamination as a plausible—though unproven—hypothesis) as the root cause of the original ceiling effect. Note: this diagnostic stayed strictly on the official DeepSeek API by disabling thinking rather than switching to a separate smaller-parameter provider checkpoint.

---

## 4. Option C (Case Study): Original Ceiling-Regime Runs

- **Run IDs:** `pilot-20261113-real` (CNY 0.45) and `main-20261113-real` (CNY 33.23) — preserved untouched in `artifacts/runs/` and summarized in [results.md](results.md), [sanity_check.md](sanity_check.md), [audit.md](audit.md), and [failure_analysis.md](failure_analysis.md).
- **Findings:** On MATH-500 L4–5 (30 problems) and AIMO 3 reference (10 problems), thinking-enabled `deepseek-flash` achieved 96.7%–100% accuracy with only 1/90 (MATH-500) and 0/30 (AIMO) diverse candidate pools. In this ceiling regime, extra inference-time compute adds cost and latency with zero measurable accuracy gain (`direct_low` dominates the Pareto frontier).

---

## 5. Manual Grading Audit Findings

All failures in `main-hmmt2026-v2-20261214` (and 19 sampled trials + 2 failures in `main-20261113-real`) were inspected manually:
1. **Unicode symbol normalization (`√` and `°`):** Caught `√69` (`prescreen`) and `74°` (`hmmt2026-27`) failing equivalence against LaTeX `\sqrt{69}` and `74^\circ`. Fixed generally in [parsing.py](../src/a6_scaling/parsing.py) and verified via unit tests and offline re-scoring.
2. **Transparent `math-verify==0.9.0` limitation on unsimplified complex radicals (`hmmt2026-07`):** On `hmmt2026-07` (gold `(3+\sqrt{6})^{-1/3} \approx 0.5682612646514545`), `low` and `high` produced an unsimplified Cardano complex cube-root expression that numerically evaluates to `0.5682612646514544 - 5.55e-17j` (mathematically equivalent to 16 decimal places), which `math-verify==0.9.0` marks `False`. Consistent with strict automated-evaluation hygiene, we do **not** hand-edit scores or add problem-specific overrides; automated metrics remain exact and reproducible, and this grading limitation is reported transparently.

---

## 6. Budget Ledger, Model-Version Record, Risks & Statements

### Complete Project Budget Ledger (Hard Cap: CNY 100)

| Run ID | Role | Trials | Unique Calls | Conservative Peak Est. (CNY) | Est. USD (@ 0.1491) | Status |
|---|---|---:|---:|---:|---:|---|
| `pilot-20261113-real` | Option C pilot | 30 | 42 | 0.452626 | \$0.07 | Completed |
| `main-20261113-real` | Option C main (MATH-500 + AIMO3 ref) | 600 | 840 | 33.228729 | \$4.95 | Completed |
| `prescreen-hmmt2026-20261213` | Option B difficulty pre-screen | 36 | 36 | 2.647844 | \$0.39 | Completed |
| `control-math500-nonthinking-20261213` | Option A non-thinking control | 60 | 180 | 0.859855 | \$0.13 | Completed |
| `main-hmmt2026-20261213` | Aborted `verifier_effort=low` probe (cost guard) | 8 / 216 | 24 | 2.558622 | \$0.38 | Interrupted (resolved) |
| `main-hmmt2026-v2-20261214` | **Option B main two-axis matrix** | **180** | **541** | **15.970613** | **\$2.38** | **Completed** |
| **Total Project Spend** | **All runs combined** | **914** | **1,663** | **CNY 55.718289** | **\$8.31** | **Well under CNY 80 pause / CNY 100 cap** |

*Note: Costs use conservative official peak CNY rates (`2 / 0.04 / 8` CNY/1M tokens). Off-peak/weekend DeepSeek billing is 50% of peak rates; actual provider deductions are lower.*

### Model-Version Record
- **Provider & Endpoint:** DeepSeek Official OpenAI-compatible API (`https://api.deepseek.com`).
- **Requested Model Alias:** `deepseek-flash` (documented as mapping to `DeepSeek-V4.1-Flash-1017`; mutable provider alias, not guaranteed immutable weights).
- **Logged `system_fingerprint`s:**
  - `pilot-20261113-real` & `main-20261113-real`: `bc19ba97cbe016479903222bb1578db6`
  - `main-hmmt2026-v2-20261214`: `bc19ba97cbe016479903222bb1578db6`, `73542ed2c8053d571c85d712aa4ac397` (recorded per call in `api_calls.jsonl`; backend serving fingerprint variation is disclosed rather than hidden).
- **Sampling Support:** DeepSeek thinking mode (`low`/`high`) uses independent unseeded repetitions (`top_p = 1.0`, `seed_supported = false`); non-thinking control (`control-math500-nonthinking-20261213`) uses `thinking: disabled` with `temperature = 0.7`.

### Risks, Fallbacks & Limitations
- **Small sample size ($n=10$ main problems $\times 2$ reps):** Wide cluster-bootstrap CIs; small differences between `none`/`outcome`/`step` at high accuracy are not statistically significant.
- **Mutable API alias & fingerprint drift:** Two backend fingerprints appeared during the v2 main run; all fingerprints are logged per call.
- **Same-model prompt verifiers:** Non-thinking prompt verifiers are not trained PRMs/OVMs and exhibit occasional strict-JSON formatting failures (~0.3%–2.5%).
- **Fallback triggered cleanly:** When `main-hmmt2026-20261213` revealed excessive token overhead from `verifier_effort="low"`, we halted at CNY 2.56 and executed the pre-registered lower-cost fallback (`verifier_effort="none"`, 10 hard questions), completing well within budget.

### Contribution Statement
- **Yunshan Tan (100%):** Experimental design, benchmark selection and difficulty pre-screening, API budget governance, manual grading audit of failure cases, error analysis, poster, and report writing.

### Generative-AI Use Statement
- Generative AI coding assistants were used to help implement and debug the evaluation harness, unit tests, data-freezing scripts, and markdown summaries. All experimental runs, API call logs, grading computations, bootstrap confidence intervals, and plots were generated deterministically from real API responses and verified via automated tests (`86/86` passing) and offline replay (`cli.py reproduce`).
