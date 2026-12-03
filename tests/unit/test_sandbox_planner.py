from __future__ import annotations

import json
from dataclasses import FrozenInstanceError

import pytest

from schemadrift_core.analysis.proposal import (
    MigrationProposal,
    ProposalStage,
    RecoveryMode,
)
from schemadrift_sandbox.planner import (
    CandidatePlan,
    CandidateStatement,
    generate_candidate_plan,
)
from schemadrift_sandbox.runner import (
    DEFAULT_CPU,
    DEFAULT_MEMORY_BYTES,
    DEFAULT_WALL_CLOCK_SECONDS,
    ResourceLimits,
)

_DIGEST = "sha256:0123456789abcdef"
_FIXTURE = "synthetic_orders_fixture"
_ROLLBACK = "Recovery is a manual, reviewed action; nothing runs automatically."


def _stage(
    order: int,
    name: str,
    *,
    description: str = "stage description",
    compatibility: tuple[str, ...] = ("old and new both work",),
    validation: tuple[str, ...] = ("verify on a disposable sandbox",),
) -> ProposalStage:
    return ProposalStage(
        order=order,
        name=name,
        description=description,
        compatibility=compatibility,
        validation=validation,
    )


def _proposal(
    stages: tuple[ProposalStage, ...],
    *,
    rollback_note: str = _ROLLBACK,
) -> MigrationProposal:
    return MigrationProposal(
        stages=stages,
        compatibility_window="window",
        dual_read_write=(),
        backfill=(),
        cleanup=(),
        risks=(),
        recovery=RecoveryMode.REVERSIBLE,
        rollback_note=rollback_note,
    )


def _plan(**kwargs: object) -> CandidatePlan:
    return generate_candidate_plan(
        _proposal((_stage(1, "expand"), _stage(2, "contract"))),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
        **kwargs,  # type: ignore[arg-type]
    )


def test_plan_id_and_query_ids_are_deterministic_across_runs() -> None:
    first = _plan()
    second = _plan()

    assert isinstance(first, CandidatePlan)
    assert first.plan_id == second.plan_id
    assert [s.query_id for s in first.statements] == [s.query_id for s in second.statements]
    assert [s.raw for s in first.statements] == [s.raw for s in second.statements]


def test_query_ids_are_stable_16_hex() -> None:
    plan = _plan()

    for statement in plan.statements:
        assert len(statement.query_id) == 16
        assert all(char in "0123456789abcdef" for char in statement.query_id)


def test_original_bytes_preserved() -> None:
    plan = _plan()

    for statement in plan.statements:
        assert isinstance(statement.raw, bytes)
        payload = json.loads(statement.raw.decode("utf-8"))
        assert payload["name"] == statement.node_type
        assert payload["order"] >= 1
        assert payload["description"]
        assert payload["compatibility"]
        assert payload["validation"]


def test_stage_order_preserved() -> None:
    stages = (_stage(1, "expand"), _stage(2, "dual-write"), _stage(3, "contract"))
    plan = generate_candidate_plan(
        _proposal(stages),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
    )

    assert [s.node_type for s in plan.statements] == [s.name for s in stages]


def test_statements_are_frozen_candidate_statements() -> None:
    plan = _plan()

    for statement in plan.statements:
        assert isinstance(statement, CandidateStatement)
        with pytest.raises(FrozenInstanceError):
            statement.node_type = "mutated"  # type: ignore[misc]


def test_coverage_records_stage_count_and_unknowns() -> None:
    stages = (
        _stage(1, "expand"),
        _stage(2, "backfill", description=""),
    )
    plan = generate_candidate_plan(
        _proposal(stages),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
    )

    assert plan.coverage["stage_count"] == 2
    assert "backfill" in plan.coverage["unknown_stages"]
    assert "expand" not in plan.coverage["unknown_stages"]


def test_resource_limits_carried_from_runner_defaults() -> None:
    plan = _plan()

    assert plan.resource_limits == ResourceLimits()
    assert plan.resource_limits.cpu == DEFAULT_CPU
    assert plan.resource_limits.memory_bytes == DEFAULT_MEMORY_BYTES
    assert plan.resource_limits.wall_clock_seconds == DEFAULT_WALL_CLOCK_SECONDS


def test_custom_resource_limits_are_carried() -> None:
    limits = ResourceLimits(cpu=1.0, memory_bytes=2 * 1024**3, wall_clock_seconds=300)
    plan = generate_candidate_plan(
        _proposal((_stage(1, "expand"),)),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=limits,
    )

    assert plan.resource_limits == limits


def test_fixture_and_digest_are_carried() -> None:
    plan = _plan()

    assert plan.fixture_id == _FIXTURE
    assert plan.postgres_image_digest == _DIGEST


def test_plan_id_depends_on_fixture_and_digest() -> None:
    base = _plan()
    other_fixture = generate_candidate_plan(
        _proposal((_stage(1, "expand"), _stage(2, "contract"))),
        fixture_id="other_fixture",
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
    )
    other_digest = generate_candidate_plan(
        _proposal((_stage(1, "expand"), _stage(2, "contract"))),
        fixture_id=_FIXTURE,
        postgres_image_digest="sha256:deadbeef",
        resource_limits=ResourceLimits(),
    )

    assert base.plan_id != other_fixture.plan_id
    assert base.plan_id != other_digest.plan_id


def test_rollback_note_sql_is_flagged_and_never_leaks_into_statements() -> None:
    plan = generate_candidate_plan(
        _proposal((_stage(1, "expand"),), rollback_note="Run DROP TABLE users; to roll back."),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
    )

    assert plan.coverage["rollback_note_sql_flagged"] is True
    for statement in plan.statements:
        assert b"drop table" not in statement.raw.lower()
        assert b";" not in statement.raw


def test_clean_rollback_note_is_not_flagged() -> None:
    plan = _plan()

    assert plan.coverage["rollback_note_sql_flagged"] is False


def test_no_executable_sql_is_synthesized() -> None:
    plan = _plan()

    for statement in plan.statements:
        lowered = statement.raw.lower()
        assert b";" not in lowered
        for token in (b"alter", b"drop", b"create", b"insert", b"update", b"delete"):
            assert token not in lowered


def test_empty_stages_produce_empty_deterministic_plan() -> None:
    first = generate_candidate_plan(
        _proposal(()),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
    )
    second = generate_candidate_plan(
        _proposal(()),
        fixture_id=_FIXTURE,
        postgres_image_digest=_DIGEST,
        resource_limits=ResourceLimits(),
    )

    assert first.statements == ()
    assert first.plan_id == second.plan_id
    assert first.coverage["stage_count"] == 0


def test_plan_is_immutable() -> None:
    plan = _plan()

    with pytest.raises(FrozenInstanceError):
        plan.plan_id = "mutated"  # type: ignore[misc]
