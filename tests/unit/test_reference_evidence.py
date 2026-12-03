from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from schemadrift.agent.state import (
    AnalysisState,
    CrossAnalysisMemoryError,
    ImmutableIndexError,
    assert_no_conversational_memory,
    new_analysis_state,
    record_reference_evidence,
    reference_evidence,
)
from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity

FORBIDDEN_FIELDS = {"messages", "history", "conversation", "memory", "chat", "turns"}


def _make_evidence(
    tenant_id,
    analysis_id,
    evidence_type=EvidenceType.REPOSITORY_REFERENCE,
    content_hash=b"hash",
):
    return Evidence(
        tenant_id=tenant_id,
        id=uuid4(),
        analysis_id=analysis_id,
        evidence_type=evidence_type,
        source_ref={"path": "app/models/user.py"},
        observed_at=datetime.now(UTC),
        source_version="commit-abc",
        content_hash=content_hash,
        redacted_excerpt=None,
        structured_value={"line": 12},
        validity=EvidenceValidity.VALID,
        created_at=datetime.now(UTC),
    )


def test_record_repository_reference_appends_immutably() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    evidence = _make_evidence(tenant_id, state.analysis_id)
    recorded = record_reference_evidence(state, evidence)
    assert isinstance(recorded, AnalysisState)
    assert recorded.evidence_refs == (evidence,)
    assert reference_evidence(recorded) == (evidence,)
    assert state.evidence_refs == ()


def test_record_runbook_appends_after_repository_reference() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    repo = _make_evidence(tenant_id, state.analysis_id, EvidenceType.REPOSITORY_REFERENCE)
    runbook = _make_evidence(tenant_id, state.analysis_id, EvidenceType.RUNBOOK)
    state = record_reference_evidence(state, repo)
    state = record_reference_evidence(state, runbook)
    assert reference_evidence(state) == (repo, runbook)


def test_non_recordable_evidence_type_raises() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    evidence = _make_evidence(tenant_id, state.analysis_id, EvidenceType.CATALOG)
    with pytest.raises(ImmutableIndexError):
        record_reference_evidence(state, evidence)


def test_tenant_mismatch_raises() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    foreign = _make_evidence(uuid4(), state.analysis_id)
    with pytest.raises(CrossAnalysisMemoryError):
        record_reference_evidence(state, foreign)


def test_empty_content_hash_raises() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    evidence = _make_evidence(tenant_id, state.analysis_id)
    object.__setattr__(evidence, "content_hash", b"")
    with pytest.raises(ValueError):
        record_reference_evidence(state, evidence)


def test_prior_state_is_unchanged_after_record() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    evidence = _make_evidence(tenant_id, state.analysis_id)
    _ = record_reference_evidence(state, evidence)
    assert state.evidence_refs == ()
    assert reference_evidence(state) == ()


def test_recorded_state_is_frozen() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    evidence = _make_evidence(tenant_id, state.analysis_id)
    recorded = record_reference_evidence(state, evidence)
    with pytest.raises(FrozenInstanceError):
        recorded.evidence_refs = ()  # type: ignore[misc]


def test_recorded_state_has_no_conversational_memory() -> None:
    tenant_id = uuid4()
    state = new_analysis_state(tenant_id, uuid4())
    evidence = _make_evidence(tenant_id, state.analysis_id)
    recorded = record_reference_evidence(state, evidence)
    assert_no_conversational_memory(recorded)


def test_evidence_refs_is_not_a_forbidden_field() -> None:
    state = new_analysis_state(uuid4(), uuid4())
    names = set(type(state).__dataclass_fields__)
    assert "evidence_refs" in names
    assert names.isdisjoint(FORBIDDEN_FIELDS)
