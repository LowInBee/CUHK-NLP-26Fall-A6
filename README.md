# A6 Test-Time Scaling Harness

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
price snapshot uses conservative peak published rates and a dated USD/CNY
conversion; recheck it against the provider before a real experiment.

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

## Resume and Artifacts

Each run directory contains:

- `run_manifest.json`: effective configuration, hashes, pricing, and status
- `status.json`: progress, budget state, and active calls
- `api_calls.jsonl`: append-only per-attempt request/response records
- `run_events.jsonl`: append-only operator decisions
- `trials.csv`: regenerated trial-level results
- `metrics.json`: accuracy, bootstrap intervals, costs, latency, and Pareto flags
- `plots/`: cost-accuracy and latency-accuracy PNGs

Resume an interrupted run only through its original manifest:

```powershell
python -m a6_scaling.cli resume --run-dir artifacts/runs/<run-id>
```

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
| Config hash differs on `resume` | The TOML was edited after the run started | Use the original config; to change parameters start a new run with a new ID. |
| Spend unexpectedly high | `usage_raw` in `api_calls.jsonl`, price snapshot date | Stop new batches; check for duplicate calls or a price change since the snapshot. |
| `score` refuses due to unresolved cost | `unknown_cost_resolved` in `status.json` | Resolve all `unknown_outcome` calls first, then re-run `score`. |
| Plot missing or blank | Was `score` run first? | Run `score` before `plot`; `plot` reads only from `metrics.json`. |

## Data Rules

Only legally obtained public data may be placed in `data/raw/`. The harness
does not access hidden competition answers, private test data, submission APIs,
or leaderboard results. AIMO and any MATH-500 fallback should be configured and
reported as separate datasets.
