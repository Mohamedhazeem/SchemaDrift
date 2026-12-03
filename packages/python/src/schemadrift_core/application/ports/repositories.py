import contextlib
from collections.abc import Iterator, Mapping, Sequence
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar, runtime_checkable
from uuid import UUID

from schemadrift_core.domain.analysis import AnalysisRun

TENANT_GUC = "app.tenant_id"
ACTOR_GUC = "app.actor_id"
_ALLOWED_GUCS = frozenset({TENANT_GUC, ACTOR_GUC})

EntityT = TypeVar("EntityT", covariant=True)


@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: UUID
    actor_id: UUID


@dataclass(frozen=True, slots=True)
class SetConfigStatement:
    name: str
    value: UUID
    is_local: bool = True

    def __post_init__(self) -> None:
        if self.name not in _ALLOWED_GUCS:
            raise ValueError(f"unapproved GUC: {self.name!r}")

    @property
    def sql(self) -> str:
        flag = "true" if self.is_local else "false"
        return f"SELECT set_config('{self.name}', %s, {flag})"

    @property
    def params(self) -> tuple[str, ...]:
        return (str(self.value),)


_current: ContextVar[TenantContext | None] = ContextVar("schemadrift_tenant_context", default=None)


def set_tenant_context(context: TenantContext) -> Token[TenantContext | None]:
    return _current.set(context)


def clear_tenant_context(token: Token[TenantContext | None]) -> None:
    _current.reset(token)


def current_tenant_context() -> TenantContext | None:
    return _current.get()


@contextlib.contextmanager
def tenant_context(context: TenantContext) -> Iterator[TenantContext]:
    token = _current.set(context)
    try:
        yield context
    finally:
        _current.reset(token)


def tenant_context_statements(context: TenantContext) -> Sequence[SetConfigStatement]:
    return (
        SetConfigStatement(TENANT_GUC, context.tenant_id),
        SetConfigStatement(ACTOR_GUC, context.actor_id),
    )


@runtime_checkable
class Repository(Protocol[EntityT]):
    def get_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> EntityT | None: ...

    def list_by_tenant(
        self, tenant_id: UUID, *, limit: int | None = None, offset: int = 0
    ) -> Sequence[EntityT]: ...

    def update_by_tenant_and_id(
        self, tenant_id: UUID, id: UUID, **changes: Any
    ) -> EntityT | None: ...

    def delete_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> bool: ...


@runtime_checkable
class AnalysisRunRepository(Repository[AnalysisRun], Protocol):
    """Write-capable repository for analysis runs (composition root dependency)."""

    def add(self, run: AnalysisRun) -> None: ...


@runtime_checkable
class UnitOfWork(Protocol):
    def set_tenant_context(self, context: TenantContext) -> None: ...

    def clear_tenant_context(self) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


@runtime_checkable
class FindingRepository(Protocol):
    """Append-only store for immutable finding rows (FR-040, T126)."""

    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, findings: Sequence[Mapping[str, Any]]
    ) -> None: ...

    def list_by_analysis(
        self, tenant_id: UUID, analysis_id: UUID
    ) -> Sequence[Mapping[str, Any]]: ...


@runtime_checkable
class EvidenceRepository(Protocol):
    """Append-only store for immutable evidence rows (FR-040, T126)."""

    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, evidence: Sequence[Mapping[str, Any]]
    ) -> None: ...

    def list_by_analysis(
        self, tenant_id: UUID, analysis_id: UUID
    ) -> Sequence[Mapping[str, Any]]: ...


__all__ = [
    "ACTOR_GUC",
    "TENANT_GUC",
    "EvidenceRepository",
    "FindingRepository",
    "Repository",
    "SetConfigStatement",
    "TenantContext",
    "UnitOfWork",
    "clear_tenant_context",
    "current_tenant_context",
    "set_tenant_context",
    "tenant_context",
    "tenant_context_statements",
]
