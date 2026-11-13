$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$runId = "smoke-$([DateTime]::UtcNow.ToString('yyyyMMddHHmmssfff'))"
$env:PYTHONPATH = Join-Path $root "src"
python -m a6_scaling.cli validate-config --config (Join-Path $root "configs/dev.toml") | Out-Null
python -m a6_scaling.cli run --config (Join-Path $root "configs/dev.toml") --run-id $runId | Out-Null
$runDir = Join-Path $root "demo/.tmp/runs/$runId"
$required = @(
  "api_calls.jsonl",
  "run_events.jsonl",
  "trials.csv",
  "run_manifest.json",
  "metrics.json",
  "plots/cost_accuracy.png",
  "plots/latency_accuracy.png"
)
foreach ($relative in $required) {
  $path = Join-Path $runDir $relative
  if (-not (Test-Path -LiteralPath $path)) {
    throw "Missing smoke artifact: $path"
  }
}
$trials = Import-Csv (Join-Path $runDir "trials.csv")
if ($trials.Count -ne 10) {
  throw "Expected 10 trials, found $($trials.Count)"
}
if (@($trials | Where-Object { $_.is_correct -ne "True" }).Count -ne 0) {
  throw "Smoke fixtures should score all 10 trials correct"
}
$calls = Get-Content (Join-Path $runDir "api_calls.jsonl") | ForEach-Object { $_ | ConvertFrom-Json }
if ($calls.Count -ne 14) {
  throw "Expected 14 unique API/mock calls, found $($calls.Count)"
}
Write-Output "Smoke run passed: $runDir"
