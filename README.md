# A6 Test-Time Scaling Harness

## Independent-verifier protocol (v2)

New runs generate fresh candidates for every condition and score each candidate
independently, even when all final answers agree. Outcome verification sees one
final answer; step verification sees one visible trajectory. Neither receives
labels. Invalid verifier output counts as a failed selection, not a hidden retry.
Legacy logs retain their original shared-pool selection semantics during replay.

Run the two-axis offline demonstration (no API key, no charges):

```powershell
$env:PYTHONPATH = (Resolve-Path "src").Path
.\.venv\Scripts\python.exe -m a6_scaling.cli run --config configs/matrix_dev.toml --run-id matrix-v2-demo
```

This runs low/high solver effort x none/outcome/step verification x two seeds
on two synthetic fixture questions: 24 trials and 120 separate mock calls.
The seed is deterministically derived for each question/condition/role/candidate,
not shared between conditions. Mock results are not evidence of real API sampling
support or research performance. The mock FX rate is only a test value.
`reasoning_effort` denotes an API budget tier, not a measured number of thoughts.

Reproduce all headline metrics and plots from logs with one offline command:

```powershell
$env:PYTHONPATH = (Resolve-Path "src").Path
.\.venv\Scripts\python.exe -m a6_scaling.cli reproduce --run-dir artifacts/runs/main-hmmt2026-v2-20261214 --output artifacts/repro/main-hmmt2026-v2-check
```

For the offline mock demonstration, run `reproduce` on `demo/.tmp/matrix_runs/matrix-v2-demo` instead. See [reports/results_v2.md](reports/results_v2.md) for the consolidated Option A + B + C findings, budget ledger, model-version record, and audit notes.

The output directory must not exist; source logs and derived results are untouched.
The same command accepts historical run directories. Replaying only needs frozen
inputs and logs; it never constructs an API client. Retained v1 prompt templates
are checked by hash without requiring new v2 templates in historical manifests.
Use a new run ID/output directory for subsequent demonstrations.

Metrics separate final selected-answer accuracy from oracle candidate pass@k
(`1 - C(n-c,k)/C(n,k)`). Unparseable candidates are wrong, not dropped. Outputs
include candidate scores, step assessments, per-seed accuracy, measured tokens
and latency, estimated CNY/USD costs and cost per correct answer. USD is null
without a dated conversion rate/source; zero successes have undefined cost per
correct answer. Three plots cover quality-cost, quality-latency and pass@k.

Before a paid matrix, freeze a separate harder main set, retain a separate
prescreen/development split, verify the endpoint's actual seed/temperature
support, and replace mock model/FX metadata with verified records. A real
configuration asserting sampling capabilities must record
`api.sampling_capability_source`. An unsupported seed is rejected rather than
silently replaced with a repetition index. Alternate HTTPS endpoints require
an explicit `api.api_key_env`; pinned-version controls require `api.model_version`.
A declared pinned model is operator-supplied provenance, not proof of immutable
provider weights. Request/response model IDs and fingerprints remain logged.
New `freeze-data` operations write a manifest beside the chosen question file
(or to `dataset.manifest_file`), never implicitly replacing the old global
manifest. Existing changed inputs still require an explicit overwrite request.

Paid runs count prior same-mode runs in their output root toward the project
budget. For another output root, enumerate previous directories in
`budget.prior_run_dirs`; `budget.external_spend_cny` records costs outside those
logs. Unknown prior billing blocks new experiments. Run paid experiments serially
against one shared output root. In-flight requests can still exceed a threshold:
keep a reserve or set a provider-side spending cap. Human grading review and
real-data difficulty screening have not been completed by the offline demo.

The sections below describe the original five-condition study. Its existing
artifacts and cost records have not been replaced by the v2 demonstration.

This repository contains a minimal, reproducible evaluation harness for comparing
five DeepSeek-Flash conditions on competition mathematics:

- `direct_low`
- `direct_high`
- `self_consistency_3`
- `outcome_verifier`
- `step_verifier`

The harness records one append-only JSON object per API/mock call, stores trial
results, computes exact-match accuracy, cost, latency, bootstrap confidence
intervals, and writes two fixed-format plots.

## Install

PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
$env:PYTHONPATH = (Resolve-Path "src").Path
```

The offline demo needs no API key and makes no network requests:

```powershell
powershell -ExecutionPolicy Bypass -File demo/run_smoke.ps1
python -m unittest discover -s demo/tests
```

## Offline Smoke Test

`configs/dev.toml` uses the local fake client, two fixture questions, all five
conditions, one repetition, and zero-cost mock pricing. Output is written under
`demo/.tmp/runs/`.

## Dataset Setup

Public data is already downloaded under `data/raw/` and frozen under
`data/frozen/`: 30 MATH-500 level 4-5 questions and 10 AIMO 3 reference
questions. `configs/math500.toml` and `configs/aimo_reference.toml` run the
datasets separately. `configs/main.toml` combines them for convenience but
retains dataset labels; never report a single combined accuracy. The AIMO CSV
is a public GitHub mirror, not a direct Kaggle download. Confirm course and
competition terms before graded use.

Validate the prepared datasets and run configurations without API calls:

```powershell
foreach ($config in @('dev', 'pilot', 'math500', 'aimo_reference', 'main')) {
  python -m a6_scaling.cli validate-config --config "configs/$config.toml"
}
```

MATH scoring uses the pinned `math-verify==0.9.0` dependency. The checked-in
price snapshot uses conservative peak CNY rates verified on 2026-11-14 UTC,
without currency conversion. Recheck it before a later experiment. Off-peak
provider deductions can be lower than the logged conservative estimate.

## Real Runs

Only the current process environment supplies the key. The key is never read
from TOML, `.env`, source code, logs, or manifests:

```powershell
$secret = Read-Host "DeepSeek API key" -AsSecureString
$env:DEEPSEEK_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
python -m a6_scaling.cli validate-config --config configs/pilot.toml
python -m a6_scaling.cli run --config configs/pilot.toml --run-id pilot-20261112
python -m a6_scaling.cli status --run-dir artifacts/runs/pilot-20261112
python -m a6_scaling.cli score --run-dir artifacts/runs/pilot-20261112
python -m a6_scaling.cli plot --run-dir artifacts/runs/pilot-20261112
```

Before a real run, manually re-verify `data/frozen/price_snapshot.json`
against current official DeepSeek prices. To replace the frozen datasets with
operator-prepared inputs, run:

```powershell
python -m a6_scaling.cli freeze-data `
  --config configs/main.toml `
  --input-questions <questions-file> `
  --input-answers <answers-file>
```

The runner does not send `max_tokens`, does not truncate visible answers, and
does not automatically retry requests whose billing outcome is unknown.
SDK retries are disabled so every actual request has its own logged attempt.
Explicit request/authentication failures stop the run instead of producing
an entire matrix of failed trials. Real configurations allow a 900-second
request timeout for difficult problems; a timeout still pauses for billing review.

The pilot selects six level 4/5 problems across different subjects. Three
candidate solvers run concurrently (at most three requests), and both verifiers
reuse the same candidates. Reported method latency is the candidate generation
wall-clock span plus the relevant verifier request, rather than the sum of
overlapping solver durations.

## Resume and Artifacts

Each run directory contains:

- `run_manifest.json`: frozen configuration/templates, source hashes, Git commit, pricing, and status
- `status.json`: progress, budget state, and active calls
- `api_calls.jsonl`: append-only per-attempt request/response records
- `run_events.jsonl`: append-only operator decisions
- `trials.csv`: regenerated trial-level results
- `metrics.json`: accuracy, bootstrap intervals, costs, latency, and Pareto flags
- `summary.csv`: readable per-dataset and per-method metrics
- `plots/`: cost-accuracy and latency-accuracy PNGs, with separate dataset panels

Resume an interrupted run only through its original manifest:

```powershell
python -m a6_scaling.cli resume --run-dir artifacts/runs/<run-id>
```

Resume and scoring read the saved manifest configuration, not a possibly
changed source TOML. Frozen dataset, pricing, and prompt hashes are checked.

If cumulative confirmed spend reaches CNY 80 the run pauses automatically
with `status = paused_budget`. Check the current spend with `status`, then
confirm you want to continue:

```powershell
python -m a6_scaling.cli status --run-dir artifacts/runs/<run-id>
python -m a6_scaling.cli resume --run-dir artifacts/runs/<run-id> --confirm-budget
```

`--confirm-budget` is only accepted while spend is between 80 and 90 CNY.
Above 90 CNY no new requests are started regardless; above 100 CNY the run
is marked `failed_budget` and cannot be continued.

If the process stopped after a request was sent but before a response was
persisted, the run pauses with `unknown_outcome`. Check the provider usage
records first, then resolve it explicitly:

```powershell
python -m a6_scaling.cli resume `
  --run-dir artifacts/runs/<run-id> `
  --resolve-unknown skip `
  --resolved-cost-cny 0
```

## Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| `DEEPSEEK_API_KEY` missing | Is the variable set in the current PowerShell session? | Re-run the `$env:DEEPSEEK_API_KEY = ...` block; never write the key to a file. |
| 401 / 403 | Key value, `base_url`, account permissions | Verify the key against the official console; do not auto-retry. |
| 429 rate-limit | `api_calls.jsonl` error entries, response headers | Wait and `resume`; consider lowering `max_concurrency` to 1–2 in a new run. |
| Timeout / `unknown_outcome` pause | `status.json active_calls`, provider usage dashboard | Verify server-side whether the request was billed, then `resume --resolve-unknown skip --resolved-cost-cny <amount>` or `retry` with `--accept-duplicate-charge-risk`. |
| `finish_reason: length` | `api_calls.jsonl`, the visible response text | Counted as invalid/wrong per spec. Do not add `max_tokens` to regenerate; start a new run if the rate is high. |
| Answer parse rate unexpectedly low | Prompt hash in manifest, raw response text | Reproduce with a fixture in `demo/fixtures`; fix the template and start a new run — never edit old logs. |
| Data file hash mismatch on `score` | `run_manifest.json dataset_files_and_sha256` vs current files | Restore the correct frozen file; do not mix dataset versions within one run. |
| `run` refuses because directory exists | The `run_id` was already used | Choose a new `--run-id`; use `resume` to continue an existing run. |
| Saved config hash differs on `resume` | Manifest configuration was altered | Restore the original manifest; changed parameters require a new run. Source TOML edits do not alter an existing run. |
| Spend unexpectedly high | `usage_raw` in `api_calls.jsonl`, price snapshot date | Stop new batches; check for duplicate calls or a price change since the snapshot. |
| `score` refuses due to unresolved cost | `unknown_cost_resolved` in `status.json` | Resolve all `unknown_outcome` calls first, then re-run `score`. |
| Plot missing or blank | Was `score` run first? | Run `score` before `plot`; `plot` reads only from `metrics.json`. |

## Rebuild Results Without API Calls

After running the pilot and main matrix, regenerate the tables, plots, execution
summary, and a review sample covering at least 20% of question IDs:

```powershell
.\.venv\Scripts\python.exe demo/rebuild_results.py `
  --run-dir artifacts/runs/pilot-20261113-real artifacts/runs/main-20261113-real `
  --output reports --opening-balance-cny 92.14 --closing-balance-cny 75.30
```

The script replays the original logs through the scorer. It never reads the API
key or makes a network request, and refuses runs that have not completed.
Outputs include `reports/results.md` and
`reports/review_sample.csv`; blank review fields are not a claim of human review.
The execution summary is separate from the course paper and poster.

The formal run used the combined fallback file only as a transport convenience;
`results.md`, `metrics.json`, and the plots report `math500` and
`aimo3_reference` separately. The 40-question main matrix completed at an
estimated CNY 33.228729, plus CNY 0.452626 for the pilot, below the CNY 80
pause threshold and CNY 100 hard limit. These estimates use conservative peak
rates. The observed account balance fell by CNY 16.84, close to the
CNY 16.840678 weekend off-peak estimate; see `reports/provider_balance_check.json`.
An account balance change is not an itemized invoice.

## Data Rules

Only legally obtained public data may be placed in `data/raw/`. The harness
does not access hidden competition answers, private test data, submission APIs,
or leaderboard results. AIMO and any MATH-500 fallback should be configured and
reported as separate datasets.
