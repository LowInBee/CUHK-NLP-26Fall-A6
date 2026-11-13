from __future__ import annotations

import hashlib
import json
import os
import tomllib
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
    if not api["mock_api"] and api["base_url"] != "https://api.deepseek.com":
        raise ValueError("Real API mode requires https://api.deepseek.com")
    if api["model"] != "deepseek-flash":
        raise ValueError("This experiment is fixed to model deepseek-flash")
    conditions = run["conditions"]
    if not conditions or any(condition not in CONDITIONS for condition in conditions):
        raise ValueError(f"Unsupported condition; expected only {CONDITIONS}")
    reasoning_effort = api.get("reasoning_effort")
    if not isinstance(reasoning_effort, dict):
        raise ValueError("Missing [api.reasoning_effort]")
    for condition in conditions:
        if reasoning_effort.get(condition) not in {"low", "high"}:
            raise ValueError(f"[api.reasoning_effort].{condition} must be 'low' or 'high'")
    if scoring["answer_format"] in {"math", "mixed"} or "math500" in str(dataset["source"]).lower():
        if scoring.get("math_evaluator") != MATH_EVALUATOR:
            raise ValueError(f"MATH scoring requires [scoring].math_evaluator = {MATH_EVALUATOR!r}")
        if math_evaluator_version() != "0.9.0":
            raise ValueError(f"{MATH_EVALUATOR} must be installed for MATH scoring")
    if int(run["repetitions"]) < 1:
        raise ValueError("repetitions must be positive")
    if float(api["top_p"]) != 1.0:
        raise ValueError("top_p must be 1.0")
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
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("DEEPSEEK_API_KEY is required for real API mode")
    return key
