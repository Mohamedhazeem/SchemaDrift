"""Per-analysis resource budgets with downward-only caps (FR-023, FR-024).

A :class:`Budget` is an immutable value object: the caps are fixed at construction
and may only be configured downward (any value above the platform default raises
``ValueError``). The ``record_*`` methods return a new ``Budget`` with the usage
counters advanced, raising :class:`BudgetExceeded` before a cap would be crossed.
Spend is tracked in integer micro-USD, never a binary float.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

__all__ = [
    "Budget",
    "BudgetExceeded",
    "BudgetRemaining",
]

_DEFAULT_MAX_REFLECTION_CYCLES = 2
_DEFAULT_MAX_TOOL_CALLS = 8
_DEFAULT_MAX_MODEL_CALLS = 3
_DEFAULT_INPUT_TOKEN_BUDGET = 40_000
_DEFAULT_OUTPUT_TOKEN_BUDGET = 8_000
_DEFAULT_SPEND_CAP_MICRO_USD = 250_000


class BudgetExceeded(RuntimeError):
    """Raised when recording usage would exceed a configured cap."""


@dataclass(frozen=True, slots=True)
class BudgetRemaining:
    reflection_cycles: int
    tool_calls: int
    model_calls: int
    input_tokens: int
    output_tokens: int
    spend_micro_usd: int


@dataclass(frozen=True, slots=True)
class Budget:
    max_reflection_cycles: int = _DEFAULT_MAX_REFLECTION_CYCLES
    max_tool_calls: int = _DEFAULT_MAX_TOOL_CALLS
    max_model_calls: int = _DEFAULT_MAX_MODEL_CALLS
    input_token_budget: int = _DEFAULT_INPUT_TOKEN_BUDGET
    output_token_budget: int = _DEFAULT_OUTPUT_TOKEN_BUDGET
    spend_cap_micro_usd: int = _DEFAULT_SPEND_CAP_MICRO_USD
    reflection_cycles: int = 0
    tool_calls: int = 0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    spend_micro_usd: int = 0

    def __post_init__(self) -> None:
        caps = {
            "max_reflection_cycles": (self.max_reflection_cycles, _DEFAULT_MAX_REFLECTION_CYCLES),
            "max_tool_calls": (self.max_tool_calls, _DEFAULT_MAX_TOOL_CALLS),
            "max_model_calls": (self.max_model_calls, _DEFAULT_MAX_MODEL_CALLS),
            "input_token_budget": (self.input_token_budget, _DEFAULT_INPUT_TOKEN_BUDGET),
            "output_token_budget": (self.output_token_budget, _DEFAULT_OUTPUT_TOKEN_BUDGET),
            "spend_cap_micro_usd": (self.spend_cap_micro_usd, _DEFAULT_SPEND_CAP_MICRO_USD),
        }
        for name, (value, default) in caps.items():
            if value > default:
                raise ValueError(f"{name} may only be configured downward (max {default})")
        counters = {
            "reflection_cycles": self.reflection_cycles,
            "tool_calls": self.tool_calls,
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "spend_micro_usd": self.spend_micro_usd,
        }
        for name, value in counters.items():
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

    def record_reflection(self) -> Budget:
        if self.reflection_cycles + 1 > self.max_reflection_cycles:
            raise BudgetExceeded("reflection cycle budget exceeded")
        return replace(self, reflection_cycles=self.reflection_cycles + 1)

    def record_tool_call(self) -> Budget:
        if self.tool_calls + 1 > self.max_tool_calls:
            raise BudgetExceeded("tool call budget exceeded")
        return replace(self, tool_calls=self.tool_calls + 1)

    def record_model_call(self, tokens_in: int, tokens_out: int, cost_micro_usd: int) -> Budget:
        if tokens_in < 0 or tokens_out < 0 or cost_micro_usd < 0:
            raise ValueError("token and cost values must be non-negative")
        if self.model_calls + 1 > self.max_model_calls:
            raise BudgetExceeded("model call budget exceeded")
        if self.input_tokens + tokens_in > self.input_token_budget:
            raise BudgetExceeded("input token budget exceeded")
        if self.output_tokens + tokens_out > self.output_token_budget:
            raise BudgetExceeded("output token budget exceeded")
        if self.spend_micro_usd + cost_micro_usd > self.spend_cap_micro_usd:
            raise BudgetExceeded("spend cap exceeded")
        return replace(
            self,
            model_calls=self.model_calls + 1,
            input_tokens=self.input_tokens + tokens_in,
            output_tokens=self.output_tokens + tokens_out,
            spend_micro_usd=self.spend_micro_usd + cost_micro_usd,
        )

    def remaining(self) -> BudgetRemaining:
        return BudgetRemaining(
            reflection_cycles=self.max_reflection_cycles - self.reflection_cycles,
            tool_calls=self.max_tool_calls - self.tool_calls,
            model_calls=self.max_model_calls - self.model_calls,
            input_tokens=self.input_token_budget - self.input_tokens,
            output_tokens=self.output_token_budget - self.output_tokens,
            spend_micro_usd=self.spend_cap_micro_usd - self.spend_micro_usd,
        )
