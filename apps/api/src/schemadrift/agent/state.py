from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from uuid import UUID

from schemadrift_core.domain.evidence import Evidence, EvidenceType

_FORBIDDEN_STATE_FIELDS = frozenset(
    {"messages", "history", "conversation", "conversational", "memory", "chat", "turns"}
)

_INDEX_KINDS = frozenset({"repository", "runbook"})

_RECORDABLE_EVIDENCE = frozenset({EvidenceType.REPOSITORY_REFERENCE, EvidenceType.RUNBOOK})


class CrossAnalysisMemoryError(RuntimeError):
    pass


class ImmutableIndexError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class VersionedIndex:
    tenant_id: UUID
    kind: str
    index_version: int
    content_hash: str

    def __post_init__(self) -> None:
        if self.kind not in _INDEX_KINDS:
            raise ImmutableIndexError(f"unknown index kind: {self.kind!r}")
        if self.index_version < 1:
            raise ImmutableIndexError("index_version must be >= 1")
        if not self.content_hash:
            raise ImmutableIndexError("content_hash is required")


class IndexRegistry:
    def __init__(self) -> None:
        self._indexes: dict[tuple[UUID, str, int], VersionedIndex] = {}

    def register(self, index: VersionedIndex) -> None:
        key = (index.tenant_id, index.kind, index.index_version)
        existing = self._indexes.get(key)
        if existing is not None and existing != index:
            raise ImmutableIndexError(
                "versioned index is immutable; a different payload already exists"
            )
        self._indexes[key] = index

    def get(self, tenant_id: UUID, kind: str, index_version: int) -> VersionedIndex | None:
        return self._indexes.get((tenant_id, kind, index_version))


@dataclass(frozen=True, slots=True)
class AnalysisState:
    tenant_id: UUID
    analysis_id: UUID
    index_refs: tuple[VersionedIndex, ...] = field(default_factory=tuple)
    evidence_refs: tuple[Evidence, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        for index in self.index_refs:
            if index.tenant_id != self.tenant_id:
                raise CrossAnalysisMemoryError(
                    "index from another tenant may not be bound to this analysis"
                )
        for evidence in self.evidence_refs:
            if evidence.tenant_id != self.tenant_id:
                raise CrossAnalysisMemoryError(
                    "evidence from another tenant may not be bound to this analysis"
                )


def new_analysis_state(tenant_id: UUID, analysis_id: UUID) -> AnalysisState:
    return AnalysisState(tenant_id=tenant_id, analysis_id=analysis_id)


def assert_isolated(state: AnalysisState, tenant_id: UUID, analysis_id: UUID) -> None:
    if state.tenant_id != tenant_id or state.analysis_id != analysis_id:
        raise CrossAnalysisMemoryError("state does not belong to the requested tenant/analysis")


def bind_index(state: AnalysisState, index: VersionedIndex) -> AnalysisState:
    if index.tenant_id != state.tenant_id:
        raise CrossAnalysisMemoryError("cannot bind an index owned by another tenant")
    return replace(state, index_refs=(*state.index_refs, index))


def record_reference_evidence(state: AnalysisState, evidence: Evidence) -> AnalysisState:
    if evidence.tenant_id != state.tenant_id:
        raise CrossAnalysisMemoryError("cannot record evidence owned by another tenant")
    if evidence.evidence_type not in _RECORDABLE_EVIDENCE:
        raise ImmutableIndexError(
            f"evidence type is not recordable as a reference: {evidence.evidence_type!r}"
        )
    if not evidence.content_hash:
        raise ValueError("content_hash is required")
    return replace(state, evidence_refs=(*state.evidence_refs, evidence))


def reference_evidence(state: AnalysisState) -> tuple[Evidence, ...]:
    return state.evidence_refs


def state_field_names() -> frozenset[str]:
    return frozenset(f.name for f in fields(AnalysisState))


def assert_no_conversational_memory(state: AnalysisState) -> None:
    leaked = state_field_names() & _FORBIDDEN_STATE_FIELDS
    if leaked:
        raise CrossAnalysisMemoryError(
            f"analysis state exposes conversational memory fields: {sorted(leaked)}"
        )


__all__ = [
    "AnalysisState",
    "CrossAnalysisMemoryError",
    "ImmutableIndexError",
    "IndexRegistry",
    "VersionedIndex",
    "assert_isolated",
    "assert_no_conversational_memory",
    "bind_index",
    "new_analysis_state",
    "record_reference_evidence",
    "reference_evidence",
    "state_field_names",
]
