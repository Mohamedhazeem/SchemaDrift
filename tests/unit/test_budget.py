import pytest

from schemadrift.agent.budget import Budget, BudgetExceeded, BudgetRemaining

DEFAULTS = {
    "max_reflection_cycles": 2,
    "max_tool_calls": 8,
    "max_model_calls": 3,
    "input_token_budget": 40_000,
    "output_token_budget": 8_000,
    "spend_cap_micro_usd": 250_000,
}


def test_defaults_are_correct() -> None:
    budget = Budget()
    for name, expected in DEFAULTS.items():
        assert getattr(budget, name) == expected


def test_downward_configuration_is_accepted() -> None:
    budget = Budget(
        max_reflection_cycles=1,
        max_tool_calls=2,
        max_model_calls=1,
        input_token_budget=100,
        output_token_budget=100,
        spend_cap_micro_usd=100,
    )
    assert budget.max_tool_calls == 2
    assert budget.spend_cap_micro_usd == 100


@pytest.mark.parametrize("name", list(DEFAULTS))
def test_upward_configuration_is_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        Budget(**{name: DEFAULTS[name] + 1})


def test_exceeding_tool_call_cap_raises() -> None:
    budget = Budget()
    for _ in range(DEFAULTS["max_tool_calls"]):
        budget = budget.record_tool_call()
    with pytest.raises(BudgetExceeded):
        budget.record_tool_call()


def test_exceeding_model_call_cap_raises() -> None:
    budget = Budget()
    for _ in range(DEFAULTS["max_model_calls"]):
        budget = budget.record_model_call(0, 0, 0)
    with pytest.raises(BudgetExceeded):
        budget.record_model_call(0, 0, 0)


def test_third_reflection_raises() -> None:
    budget = Budget()
    budget = budget.record_reflection()
    budget = budget.record_reflection()
    with pytest.raises(BudgetExceeded):
        budget.record_reflection()


def test_exceeding_input_token_budget_raises() -> None:
    budget = Budget()
    with pytest.raises(BudgetExceeded):
        budget.record_model_call(DEFAULTS["input_token_budget"] + 1, 0, 0)


def test_exceeding_output_token_budget_raises() -> None:
    budget = Budget()
    with pytest.raises(BudgetExceeded):
        budget.record_model_call(0, DEFAULTS["output_token_budget"] + 1, 0)


def test_exceeding_spend_cap_raises() -> None:
    budget = Budget()
    with pytest.raises(BudgetExceeded):
        budget.record_model_call(0, 0, DEFAULTS["spend_cap_micro_usd"] + 1)


def test_spend_is_tracked_in_integer_micro_usd() -> None:
    budget = Budget().record_model_call(100, 50, 1_000)
    remaining = budget.remaining()
    assert isinstance(remaining, BudgetRemaining)
    assert isinstance(remaining.spend_micro_usd, int)
    assert remaining.spend_micro_usd == DEFAULTS["spend_cap_micro_usd"] - 1_000


def test_record_returns_new_instance_without_mutating_original() -> None:
    original = Budget()
    updated = original.record_tool_call()
    assert original.tool_calls == 0
    assert updated.tool_calls == 1


def test_remaining_reflects_consumption() -> None:
    budget = Budget().record_tool_call().record_reflection()
    remaining = budget.remaining()
    assert remaining.tool_calls == DEFAULTS["max_tool_calls"] - 1
    assert remaining.reflection_cycles == DEFAULTS["max_reflection_cycles"] - 1
