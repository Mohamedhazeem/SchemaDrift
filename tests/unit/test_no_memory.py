from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest

from schemadrift.agent.state import (
    AnalysisState,
    CrossAnalysisMemoryError,
    ImmutableIndexError,
    IndexRegistry,
    VersionedIndex,
    assert_isolated,
    assert_no_conversational_memory,
    bind_index,
    new_analysis_state,
    state_field_names,
)

FORBIDDEN_FIELDS = {"messages", "history", "conversation", "memory", "chat", "turns"}


def test_state_field_names_are_exactly_the_allowed_set() -> None:
    assert state_field_names() == {"tenant_id", "analysis_id", "index_refs"}


def test_state_field_names_are_disjoint_from_forbidden_fields() -> None:
    assert state_field_names().isdisjoint(FORBIDDEN_FIELDS)


def test_assert_no_conversational_memory_passes() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    assert_no_conversational_memory(state)


def test_analysis_state_instance_has_no_conversational_fields() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    names = set(type(state).__dataclass_fields__)
    assert names.isdisjoint(FORBIDDEN_FIELDS)


def test_analysis_state_is_frozen() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    with pytest.raises(FrozenInstanceError):
        state.tenant_id = uuid4()  # type: ignore[misc]


def test_binding_index_from_another_tenant_raises() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    foreign = VersionedIndex(
        tenant_id=uuid4(), kind="repository", index_version=1, content_hash="hash"
    )
    with pytest.raises(CrossAnalysisMemoryError):
        bind_index(state, foreign)


def test_same_tenant_bind_index_works() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    index = VersionedIndex(
        tenant_id=tenant_id, kind="repository", index_version=1, content_hash="hash"
    )
    bound = bind_index(state, index)
    assert isinstance(bound, AnalysisState)
    assert bound.index_refs == (index,)
    assert bound.tenant_id == tenant_id


def test_assert_isolated_accepts_matching_tenant_and_analysis() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    assert_isolated(state, state.tenant_id, state.analysis_id)


def test_assert_isolated_rejects_mismatched_tenant() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    with pytest.raises(CrossAnalysisMemoryError):
        assert_isolated(state, uuid4(), state.analysis_id)


def test_assert_isolated_rejects_mismatched_analysis() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    with pytest.raises(CrossAnalysisMemoryError):
        assert_isolated(state, state.tenant_id, uuid4())


def test_versioned_index_is_frozen() -> None:
    index = VersionedIndex(tenant_id=uuid4(), kind="runbook", index_version=1, content_hash="hash")
    with pytest.raises(FrozenInstanceError):
        index.content_hash = "other"  # type: ignore[misc]


def test_registering_different_payload_for_same_key_raises() -> None:
    tenant_id = uuid4()
    registry = IndexRegistry()
    registry.register(
        VersionedIndex(
            tenant_id=tenant_id, kind="repository", index_version=1, content_hash="hash-a"
        )
    )
    with pytest.raises(ImmutableIndexError):
        registry.register(
            VersionedIndex(
                tenant_id=tenant_id, kind="repository", index_version=1, content_hash="hash-b"
            )
        )


def test_registering_identical_payload_is_idempotent() -> None:
    tenant_id = uuid4()
    registry = IndexRegistry()
    index = VersionedIndex(
        tenant_id=tenant_id, kind="runbook", index_version=2, content_hash="hash"
    )
    registry.register(index)
    registry.register(index)
    assert registry.get(tenant_id, "runbook", 2) == index


@pytest.mark.parametrize("kind", ["unknown", "schema", ""])
def test_unknown_index_kind_is_rejected(kind: str) -> None:
    with pytest.raises(ImmutableIndexError):
        VersionedIndex(tenant_id=uuid4(), kind=kind, index_version=1, content_hash="hash")


def test_index_version_below_one_is_rejected() -> None:
    with pytest.raises(ImmutableIndexError):
        VersionedIndex(tenant_id=uuid4(), kind="repository", index_version=0, content_hash="hash")
