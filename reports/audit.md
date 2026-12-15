# Agent Inspection

## MATH-500 Sample

Run: `main-20261113-real`.

The deterministic every-fifth-question sample contains 6 of 30 MATH-500
questions (20%). All three repetitions and all five methods were retained,
covering 90 trial outcomes and 36 verifier selections.

The original `FINAL_ANSWER` lines, normalized trial answers, verifier responses,
selected candidate IDs, and frozen answers were inspected. All sampled
answers parsed correctly, and every selected ID matched an existing candidate
and the corresponding original verifier response.

| Question | Original answer form | Independent mathematical check |
|---|---|---|
| `math500-001` | `\([-2,7]\)` | Factoring gives `(x-7)(x+2) <= 0`, including both endpoints. |
| `math500-006` | `63` | Strict interior coordinates give `9 * 7 = 63` lattice points. |
| `math500-011` | `4` | The first 100 odd integers sum to `10000`, whose remainder modulo 7 is 4. |
| `math500-016` | `\(\frac{11}{2}\)` | The radicand is `10*x - 55`; its smallest allowed input is `11/2`. |
| `math500-021` | `\(\frac{3840}{289}\)` | In the 8-15-17 right triangle, `AD=64/17`, `CD=120/17`, and the area is half their product. |
| `math500-026` | `1440` | CRT gives `439 + 1001*t`; 1440 is the largest value below 2010. |

All 90 sampled outcomes were correct. The observed wrong answer outside this
fixed sample, `math500-014`, was also inspected and is documented in
[failure_analysis.md](failure_analysis.md). It remains counted as wrong.

The main run's 16 frozen source-file SHA-256 hashes were rechecked during
execution and matched the files used to start the experiment. No prompt was
changed after the formal run began.

This is an agent inspection record. It is not a human review signature.
The generated `review_sample.csv` retains blank human review fields.
