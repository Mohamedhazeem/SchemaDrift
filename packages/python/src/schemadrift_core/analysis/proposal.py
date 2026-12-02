from __future__ import annotations

from dataclasses import dataclass

_INDICATIVE_NOTE = (
    "Environment differences invalidate a direct comparison; results are "
    "indicative only and are not a production performance benchmark."
)
_COMPARABLE_NOTE = (
    "Plans share the same PostgreSQL version, settings, and fixture; comparison "
    "is valid for this environment only and is not a production performance "
    "benchmark."
)


@dataclass(frozen=True, slots=True)
class PlanEnvironment:
    postgres_version: str
    settings: frozenset[tuple[str, str]]
    fixture_id: str


@dataclass(frozen=True, slots=True)
class PlanComparison:
    comparable: bool
    differences: tuple[str, ...]
    note: str


def _environment_differences(env_a: PlanEnvironment, env_b: PlanEnvironment) -> tuple[str, ...]:
    differences: list[str] = []
    if env_a.postgres_version != env_b.postgres_version:
        differences.append(
            f"postgres_version mismatch: {env_a.postgres_version!r} != {env_b.postgres_version!r}"
        )
    if env_a.settings != env_b.settings:
        only_a = sorted(env_a.settings - env_b.settings)
        only_b = sorted(env_b.settings - env_a.settings)
        differences.append(f"settings mismatch: only_in_a={only_a!r} only_in_b={only_b!r}")
    if env_a.fixture_id != env_b.fixture_id:
        differences.append(f"fixture_id mismatch: {env_a.fixture_id!r} != {env_b.fixture_id!r}")
    return tuple(differences)


def compare_plans(
    env_a: PlanEnvironment,
    plan_a: object,
    env_b: PlanEnvironment,
    plan_b: object,
) -> PlanComparison:
    differences = _environment_differences(env_a, env_b)
    comparable = not differences
    note = _COMPARABLE_NOTE if comparable else _INDICATIVE_NOTE
    return PlanComparison(comparable=comparable, differences=differences, note=note)


__all__ = [
    "PlanComparison",
    "PlanEnvironment",
    "compare_plans",
]
