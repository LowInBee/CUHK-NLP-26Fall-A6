from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from .schemas import PriceSnapshot


def money(value: Decimal | str | int | float) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def calculate_cost(
    usage: dict[str, Any],
    snapshot: PriceSnapshot,
) -> tuple[Decimal, Decimal, Decimal]:
    prompt_tokens = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
    completion_tokens = int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)
    details = usage.get("prompt_tokens_details") or usage.get("input_token_details") or {}
    cached = int(
        usage.get(
            "prompt_cache_hit_tokens",
            usage.get("cached_input_tokens", details.get("cached_tokens", details.get("cached_input_tokens", 0))),
        ) or 0
    )
    uncached = max(prompt_tokens - cached, 0)
    input_cost = (
        Decimal(uncached) * snapshot.uncached_input_cny_per_million_tokens
        + Decimal(cached) * snapshot.cached_input_cny_per_million_tokens
    ) / Decimal(1_000_000)
    output_cost = Decimal(completion_tokens) * snapshot.output_cny_per_million_tokens / Decimal(1_000_000)
    return input_cost, output_cost, input_cost + output_cost


@dataclass
class BudgetState:
    hard_limit_cny: Decimal
    pause_at_cny: Decimal
    no_new_batch_at_cny: Decimal
    confirmed_cny: Decimal = Decimal("0")
    unknown_cny: Decimal = Decimal("0")
    budget_confirmed: bool = False

    def can_start_request(self) -> bool:
        total = self.confirmed_cny + self.unknown_cny
        return total < self.no_new_batch_at_cny and (self.budget_confirmed or total < self.pause_at_cny)

    def state(self) -> str:
        total = self.confirmed_cny + self.unknown_cny
        if total >= self.hard_limit_cny:
            return "failed_budget"
        if self.unknown_cny > 0:
            return "paused_unknown_outcome"
        if total >= self.no_new_batch_at_cny:
            return "paused_budget"
        if total >= self.pause_at_cny:
            return "paused_budget"
        return "running"

    def add_confirmed(self, value: Decimal | str) -> None:
        self.confirmed_cny += Decimal(str(value))

    def add_unknown(self, value: Decimal | str) -> None:
        self.unknown_cny += Decimal(str(value))

