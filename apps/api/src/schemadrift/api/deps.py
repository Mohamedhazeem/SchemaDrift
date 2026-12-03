"""Composition providers for the HTTP interface layer (T032, T034).

These providers are the composition root for the API process. They expose the
verified authentication context and the abstract ports the routers depend on.
The default providers are in-memory fakes so the API can boot without a live
database, object store, or model provider; production wiring replaces them at the
process boundary. No provider here grants a new capability: the routers still
authorize every request and the domain rules remain deterministic.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request

from schemadrift.agent.approvals import InMemoryApprovalStore
from schemadrift.api.middleware_auth import AuthError, get_actor_id, get_tenant_id
from schemadrift.application.upload import validate_upload
from schemadrift_core.analysis.parser.adapter import PARSER_VERSION, ParseOutcome, parse_migration
from schemadrift_core.application.ports.object_store import ObjectRef, ObjectStore
from schemadrift_core.application.ports.repositories import TenantContext, UnitOfWork
from schemadrift_core.domain.analysis import AnalysisRun

__all__ = [
    "AuthContext",
    "DefaultParser",
    "InMemoryAnalysisRepository",
    "InMemoryApprovalStore",
    "InMemoryObjectStore",
    "InMemoryUnitOfWork",
    "ReferenceDirectory",
    "TenantContext",
    "get_analysis_repo",
    "get_approval_store",
    "get_object_store",
    "get_parser",
    "get_reference_directory",
    "get_uow",
    "require_auth",
    "validate_upload",
]


@dataclass(frozen=True, slots=True)
class AuthContext:
    tenant_id: UUID
    actor_id: UUID


def require_auth(request: Request) -> AuthContext:
    try:
        tenant_id = UUID(get_tenant_id(request))
        actor_id = UUID(get_actor_id(request))
    except (AuthError, ValueError):
        raise HTTPException(status_code=401, detail={"code": "UNAUTHORIZED"}) from None
    return AuthContext(tenant_id=tenant_id, actor_id=actor_id)


class InMemoryObjectStore:
    def __init__(self) -> None:
        self._objects: dict[tuple[str, str], bytes] = {}

    def put_object(
        self,
        tenant_id: str,
        artifact_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> ObjectRef:
        self._objects[(tenant_id, artifact_key)] = data
        return ObjectRef(tenant_id=tenant_id, artifact_key=artifact_key)

    def get_object(self, ref: ObjectRef) -> bytes:
        return self._objects[(ref.tenant_id, ref.artifact_key)]

    def delete_object(self, ref: ObjectRef) -> None:
        self._objects.pop((ref.tenant_id, ref.artifact_key), None)

    def signed_url(self, ref: ObjectRef, *, expires_seconds: int = 300) -> str:
        return ""


class InMemoryUnitOfWork:
    def __init__(self) -> None:
        self._context: TenantContext | None = None
        self.commits = 0
        self.rollbacks = 0

    def set_tenant_context(self, context: TenantContext) -> None:
        self._context = context

    def clear_tenant_context(self) -> None:
        self._context = None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class InMemoryAnalysisRepository:
    def __init__(self) -> None:
        self.rows: dict[tuple[UUID, UUID], AnalysisRun] = {}

    def add(self, run: AnalysisRun) -> None:
        self.rows[(run.tenant_id, run.id)] = run

    def get_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> AnalysisRun | None:
        return self.rows.get((tenant_id, id))

    def list_by_tenant(self, tenant_id: UUID, *, limit: int | None = None) -> Sequence[AnalysisRun]:
        runs = [run for (row_tenant, _), run in self.rows.items() if row_tenant == tenant_id]
        return runs[:limit] if limit is not None else runs

    def update_by_tenant_and_id(
        self, tenant_id: UUID, id: UUID, **changes: Any
    ) -> AnalysisRun | None:
        key = (tenant_id, id)
        current = self.rows.get(key)
        if current is None:
            return None
        updated = replace(current, **changes)
        self.rows[key] = updated
        return updated

    def delete_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> bool:
        return self.rows.pop((tenant_id, id), None) is not None


class DefaultParser:
    version = PARSER_VERSION

    def parse(self, sql: str, *, target_major: int) -> ParseOutcome:
        return parse_migration(sql, target_major=target_major)


@dataclass(frozen=True, slots=True)
class ReferenceDirectory:
    profile_ids: frozenset[UUID] = field(default_factory=frozenset)
    snapshot_ids: frozenset[UUID] = field(default_factory=frozenset)

    def has_profile(self, profile_id: UUID) -> bool:
        return profile_id in self.profile_ids

    def has_snapshot(self, snapshot_id: UUID | None) -> bool:
        return snapshot_id is None or snapshot_id in self.snapshot_ids


def get_object_store() -> ObjectStore:
    return InMemoryObjectStore()


def get_uow() -> UnitOfWork:
    return InMemoryUnitOfWork()


def get_analysis_repo() -> InMemoryAnalysisRepository:
    return InMemoryAnalysisRepository()


def get_parser() -> DefaultParser:
    return DefaultParser()


def get_reference_directory() -> ReferenceDirectory:
    return ReferenceDirectory()


def get_approval_store() -> InMemoryApprovalStore:
    return InMemoryApprovalStore()
