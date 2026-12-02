from __future__ import annotations

from schemadrift_core.analysis.proposal import (
    PlanComparison,
    PlanEnvironment,
    compare_plans,
)


def _env(
    version: str = "18.7",
    settings: frozenset[tuple[str, str]] = frozenset({("work_mem", "4MB")}),
    fixture: str = "fixture-a",
) -> PlanEnvironment:
    return PlanEnvironment(postgres_version=version, settings=settings, fixture_id=fixture)


def test_identical_environment_is_comparable() -> None:
    env = _env()
    result = compare_plans(env, "plan-a", env, "plan-b")
    assert isinstance(result, PlanComparison)
    assert result.comparable is True
    assert result.differences == ()


def test_differing_version_is_not_comparable() -> None:
    result = compare_plans(_env(version="18.7"), "a", _env(version="17.6"), "b")
    assert result.comparable is False
    assert any("postgres_version" in d for d in result.differences)


def test_differing_settings_is_listed() -> None:
    a = _env(settings=frozenset({("work_mem", "4MB")}))
    b = _env(settings=frozenset({("work_mem", "8MB")}))
    result = compare_plans(a, "a", b, "b")
    assert result.comparable is False
    assert any("settings" in d for d in result.differences)


def test_differing_fixture_is_listed() -> None:
    result = compare_plans(_env(fixture="fixture-a"), "a", _env(fixture="fixture-b"), "b")
    assert result.comparable is False
    assert any("fixture_id" in d for d in result.differences)


def test_multiple_differences_are_all_listed() -> None:
    a = _env(version="18.7", fixture="fixture-a")
    b = _env(version="16.4", fixture="fixture-b")
    result = compare_plans(a, "a", b, "b")
    assert result.comparable is False
    assert len(result.differences) == 2


def test_result_never_claims_performance_proof() -> None:
    env = _env()
    comparable = compare_plans(env, "a", env, "b")
    not_comparable = compare_plans(_env(version="17.6"), "a", env, "b")
    for result in (comparable, not_comparable):
        note = result.note.lower()
        assert "not a production performance benchmark" in note
        assert "proof" not in note
        assert "indicative" in note or "valid for this environment" in note
