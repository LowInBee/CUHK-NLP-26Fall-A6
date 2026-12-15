from __future__ import annotations

import hashlib
import json
import os
import math
import tomllib
from datetime import date
from urllib.parse import urlparse
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from .schemas import PriceSnapshot
from .scoring import MATH_EVALUATOR, math_evaluator_version

CONDITIONS = (
    "direct_low",
    "direct_high",
    "self_consistency_3",
    "outcome_verifier",
    "step_verifier",
)


def project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


def _resolve(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


@dataclass(frozen=True)
class Config:
    root: Path
    source_path: Path
    raw: dict[str, Any]
    dataset: dict[str, Any]
    run: dict[str, Any]
    api: dict[str, Any]
    budget: dict[str, Any]
    scoring: dict[str, Any]

    @property
    def mock_api(self) -> bool:
        return self.api["mock_api"]

    @property
    def question_file(self) -> Path:
        return _resolve(self.root, self.dataset["question_file"])

    @property
    def answer_file(self) -> Path:
        return _resolve(self.root, self.dataset["answer_file"])

    @property
    def price_snapshot_path(self) -> Path:
        return _resolve(self.root, self.budget["price_snapshot"])

    @property
    def output_root(self) -> Path:
        return _resolve(self.root, self.run["output_root"])

    def effective_without_secrets(self) -> dict[str, Any]:
        value = json.loads(json.dumps(self.raw))
        value.setdefault("paths", {})
        value["paths"] = {
            "project_root": str(self.root),
            "question_file": str(self.question_file),
            "answer_file": str(self.answer_file),
            "price_snapshot": str(self.price_snapshot_path),
            "output_root": str(self.output_root),
        }
        return value

    def config_sha256(self) -> str:
        payload = json.dumps(self.effective_without_secrets(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


def load_config(path: str | Path) -> Config:
    source_path = Path(path).resolve()
    root = project_root()
    with source_path.open("rb") as handle:
        raw = tomllib.load(handle)
    for section in ("dataset", "run", "api", "budget", "scoring"):
        if section not in raw or not isinstance(raw[section], dict):
            raise ValueError(f"Missing TOML section [{section}]")
    dataset, run, api, budget, scoring = (
        raw["dataset"],
        raw["run"],
        raw["api"],
        raw["budget"],
        raw["scoring"],
    )
    required = {
        "dataset": ("source", "question_file", "answer_file", "split"),
        "run": ("repetitions", "conditions", "max_concurrency", "retry_transport_once", "output_root"),
        "api": ("mock_api", "model", "base_url", "top_p", "timeout_seconds"),
        "budget": ("hard_limit_cny", "pause_at_cny", "no_new_batch_at_cny", "price_snapshot"),
        "scoring": ("answer_format", "invalid_is_wrong"),
    }
    for section, fields in required.items():
        values = raw[section]
        for field in fields:
            if field not in values:
                raise ValueError(f"Missing [{section}].{field}")
    if not isinstance(api["mock_api"], bool):
        raise ValueError("[api].mock_api must be an explicit boolean")
    if not isinstance(run["output_root"], str) or not run["output_root"].strip():
        raise ValueError("[run].output_root must be explicit")
    if not isinstance(budget["price_snapshot"], str) or not budget["price_snapshot"].strip():
        raise ValueError("[budget].price_snapshot must be explicit")
    if api["mock_api"] and not str(api["model"]).strip():
        raise ValueError("Mock mode still requires an explicit model")
    endpoint = urlparse(api["base_url"])
    if not api["mock_api"] and (endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.password):
        raise ValueError("Real API mode requires an HTTPS endpoint without embedded credentials")
    if not isinstance(api["model"], str) or not api["model"].strip():
        raise ValueError("An explicit model identifier is required")
    conditions = run["conditions"]
    if not conditions or any(condition not in CONDITIONS for condition in conditions):
        raise ValueError(f"Unsupported condition; expected only {CONDITIONS}")
    reasoning_effort = api.get("reasoning_effort")
    if not isinstance(reasoning_effort, dict):
        raise ValueError("Missing [api.reasoning_effort]")
    for condition in conditions:
        if reasoning_effort.get(condition) not in {"none", "low", "high"}:
            raise ValueError(f"[api.reasoning_effort].{condition} must be 'none', 'low', or 'high'")
    if scoring["answer_format"] in {"math", "mixed"} or "math500" in str(dataset["source"]).lower():
        if scoring.get("math_evaluator") != MATH_EVALUATOR:
            raise ValueError(f"MATH scoring requires [scoring].math_evaluator = {MATH_EVALUATOR!r}")
        if math_evaluator_version() != "0.9.0":
            raise ValueError(f"{MATH_EVALUATOR} must be installed for MATH scoring")
    if int(run["repetitions"]) < 1:
        raise ValueError("repetitions must be positive")
    if not 1 <= int(run["max_concurrency"]) <= 3:
        raise ValueError("max_concurrency must be between 1 and 3")
    if not 0 < float(api["top_p"]) <= 1:
        raise ValueError("top_p must be in (0, 1]")
    validate_experiment(raw)
    question_ids = dataset.get("question_ids", [])
    if not isinstance(question_ids, list):
        raise ValueError("[dataset].question_ids must be a list")
    if source_path.name == "pilot.toml" and not 4 <= len(question_ids) <= 6:
        raise ValueError("pilot.toml must list 4-6 question IDs")
    if source_path.name == "dev.toml" and not 1 <= len(question_ids) <= 2:
        raise ValueError("dev.toml must list 1-2 question IDs")
    config = Config(root, source_path, raw, dataset, run, api, budget, scoring)
    validate_price_snapshot(config, require_exists=True)
    return config


def validate_experiment(raw: dict[str, Any]) -> None:
    api, budget = raw["api"], raw["budget"]
    for capability in ("seed_supported", "temperature_supported", "thinking_enabled", "pinned_model"):
        if capability in api and not isinstance(api[capability], bool):
            raise ValueError(f"[api].{capability} must be boolean")
    if "temperature" in api:
        temperature = api["temperature"]
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not math.isfinite(temperature) or not 0 <= temperature <= 2:
            raise ValueError("temperature must be a finite number in [0, 2]")
        if not api.get("temperature_supported", False):
            raise ValueError("temperature requires temperature_supported=true after checking the provider")
    if api.get("pinned_model") and not api.get("model_version"):
        raise ValueError("Pinned models require an explicit model_version record")
    if not api["mock_api"] and (api.get("seed_supported") or api.get("temperature_supported")) and not api.get("sampling_capability_source"):
        raise ValueError("Record sampling_capability_source before asserting real API sampling support")
    thresholds = [Decimal(str(budget[key])) for key in ("pause_at_cny", "no_new_batch_at_cny", "hard_limit_cny")]
    if any(not value.is_finite() for value in thresholds) or not 0 < thresholds[0] <= thresholds[1] <= thresholds[2]:
        raise ValueError("Budget thresholds must be positive, finite and ordered")
    external = Decimal(str(budget.get("external_spend_cny", "0")))
    if not external.is_finite() or external < 0:
        raise ValueError("external_spend_cny must be finite and non-negative")
    if not isinstance(budget.get("prior_run_dirs", []), list):
        raise ValueError("prior_run_dirs must be a list of run directories")
    if "usd_per_cny" in budget:
        rate = Decimal(str(budget["usd_per_cny"]))
        if not rate.is_finite() or rate <= 0 or not budget.get("fx_source"):
            raise ValueError("USD conversion requires a positive rate and fx_source")
        date.fromisoformat(str(budget["fx_date"]))
    matrix = raw.get("matrix")
    if matrix is None:
        return
    for field, allowed in (("solver_efforts", {"none", "low", "high"}), ("verifier_strengths", {"none", "outcome", "step"})):
        values = matrix.get(field)
        if not isinstance(values, list) or not values or any(value not in allowed for value in values) or len(set(values)) != len(values):
            raise ValueError(f"Invalid [matrix].{field}")
    if matrix.get("verifier_effort") not in {"none", "low", "high"}:
        raise ValueError("matrix.verifier_effort must be none, low, or high")
    if "share_candidates_across_verifiers" in matrix and not isinstance(matrix["share_candidates_across_verifiers"], bool):
        raise ValueError("matrix.share_candidates_across_verifiers must be boolean")
    count = matrix.get("candidate_count")
    if type(count) is not int or count < 1:
        raise ValueError("matrix.candidate_count must be a positive integer")
    seeds = matrix.get("seeds")
    if seeds is not None:
        if not isinstance(seeds, list) or len(seeds) < 2 or any(type(seed) is not int or not 0 <= seed < 2**31 for seed in seeds) or len(set(seeds)) != len(seeds):
            raise ValueError("A matrix requires at least two distinct integer sampling seeds")
        if not api.get("seed_supported", False):
            raise ValueError("Matrix seeds require seed_supported=true; repetitions are not sampling seeds")
        if int(raw["run"]["repetitions"]) != len(seeds):
            raise ValueError("run.repetitions must equal the number of matrix seeds")
    elif int(raw["run"]["repetitions"]) < 2:
        raise ValueError("An unseeded matrix requires run.repetitions >= 2")
    ks = matrix.get("pass_k")
    if not isinstance(ks, list) or not ks or any(type(k) is not int or not 1 <= k <= count for k in ks) or len(set(ks)) != len(ks):
        raise ValueError("matrix.pass_k must contain distinct integers between 1 and candidate_count")


def load_price_snapshot(config: Config) -> PriceSnapshot:
    path = config.price_snapshot_path
    if not path.exists():
        raise FileNotFoundError(f"Price snapshot not found: {path}")
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    required = (
        "snapshot_id",
        "source",
        "captured_at_utc",
        "currency",
        "uncached_input_cny_per_million_tokens",
        "cached_input_cny_per_million_tokens",
        "output_cny_per_million_tokens",
    )
    missing = [field for field in required if field not in data]
    if missing:
        raise ValueError(f"Price snapshot missing fields: {', '.join(missing)}")
    if data["currency"] != "CNY":
        raise ValueError("Price snapshot currency must be CNY")
    values = {}
    for field in required[4:]:
        value = data[field]
        if not isinstance(value, str):
            raise ValueError(f"Price field {field} must be a decimal string")
        decimal = Decimal(value)
        if decimal < 0:
            raise ValueError(f"Price field {field} cannot be negative")
        values[field] = decimal
    return PriceSnapshot(
        snapshot_id=str(data["snapshot_id"]),
        source=str(data["source"]),
        captured_at_utc=str(data["captured_at_utc"]),
        currency="CNY",
        **values,
    )


def validate_price_snapshot(config: Config, require_exists: bool = True) -> None:
    if require_exists:
        snapshot = load_price_snapshot(config)
        if not config.mock_api and snapshot.source == "mock":
            raise ValueError("Real API mode cannot use a mock price snapshot")
        if config.mock_api and (
            snapshot.source != "mock"
            or any(
                value != 0
                for value in (
                    snapshot.uncached_input_cny_per_million_tokens,
                    snapshot.cached_input_cny_per_million_tokens,
                    snapshot.output_cny_per_million_tokens,
                )
            )
        ):
            raise ValueError("Mock mode requires zero-cost prices with source='mock'")


def api_key_required(config: Config) -> str:
    if config.mock_api:
        raise RuntimeError("Mock mode must not request an API key")
    variable = config.api.get("api_key_env", "DEEPSEEK_API_KEY")
    if config.api.get("base_url") != "https://api.deepseek.com" and "api_key_env" not in config.api:
        raise ValueError("A different API endpoint requires an explicit api_key_env")
    key = os.environ.get(variable)
    if not key:
        raise RuntimeError(f"{variable} is required for real API mode")
    return key
