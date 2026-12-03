"""Composition providers for the HTTP interface layer (T032, T034).

These providers are the composition root for the API process. They expose the
verified authentication context and the abstract ports the routers depend on.
The default providers are in-memory fakes so the API can boot without a live
database, object store, or model provider; production wiring replaces them at the
process boundary. No provider here grants a new capability: the routers still
authorize every request and the domain rules remain deterministic.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from schemadrift.agent.approvals import ApprovalStore, InMemoryApprovalStore
from schemadrift.api.middleware_auth import AuthError, get_actor_id, get_tenant_id
from schemadrift.application.notifications import Notifier, build_notifier
from schemadrift.application.upload import validate_upload
from schemadrift.infrastructure.persistence import (
    DatabaseSession,
    database_url_from_env,
    get_pool,
)
from schemadrift_core.analysis.parser.adapter import PARSER_VERSION, ParseOutcome, parse_migration
from schemadrift_core.application.ports.object_store import ObjectRef, ObjectStore
from schemadrift_core.application.ports.repositories import (
    AnalysisRunRepository,
    EvidenceRepository,
    FindingRepository,
    TenantContext,
    UnitOfWork,
)
from schemadrift_core.domain.analysis import AnalysisRun

__all__ = [
    "AuthContext",
    "DefaultParser",
    "InMemoryAnalysisRepository",
    "InMemoryApprovalStore",
    "InMemoryEvidenceRepository",
    "InMemoryFindingRepository",
    "InMemoryObjectStore",
    "InMemorySandboxRunner",
    "InMemoryUnitOfWork",
    "ReferenceDirectory",
    "TenantContext",
    "get_analysis_repo",
    "get_approval_store",
    "get_audit_ref_store",
    "get_evidence_repo",
    "get_finding_repo",
    "get_idempotency_store",
    "get_object_store",
    "get_notifier",
    "get_parser",
    "get_reference_directory",
    "get_sandbox_runner",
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

    def list_by_tenant(
        self, tenant_id: UUID, *, limit: int | None = None, offset: int = 0
    ) -> Sequence[AnalysisRun]:
        runs = [run for (row_tenant, _), run in self.rows.items() if row_tenant == tenant_id]
        runs.sort(key=lambda run: (run.created_at, run.id), reverse=True)
        offset = max(0, offset)
        if limit is None:
            return runs[offset:]
        return runs[offset : offset + max(0, limit)]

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


class InMemoryFindingRepository:
    """Append-only in-memory finding store keyed by (tenant, analysis)."""

    def __init__(self) -> None:
        self._rows: dict[tuple[UUID, UUID], list[dict[str, Any]]] = {}

    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, findings: Sequence[Mapping[str, Any]]
    ) -> None:
        if not findings:
            return
        self._rows.setdefault((tenant_id, analysis_id), []).extend(dict(item) for item in findings)

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[dict[str, Any]]:
        return tuple(self._rows.get((tenant_id, analysis_id), ()))


class InMemoryEvidenceRepository:
    """Append-only in-memory evidence store keyed by (tenant, analysis)."""

    def __init__(self) -> None:
        self._rows: dict[tuple[UUID, UUID], list[dict[str, Any]]] = {}

    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, evidence: Sequence[Mapping[str, Any]]
    ) -> None:
        if not evidence:
            return
        self._rows.setdefault((tenant_id, analysis_id), []).extend(dict(item) for item in evidence)

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[dict[str, Any]]:
        return tuple(self._rows.get((tenant_id, analysis_id), ()))


@dataclass(frozen=True, slots=True)
class ReferenceDirectory:
    profile_ids: frozenset[UUID] = field(default_factory=frozenset)
    snapshot_ids: frozenset[UUID] = field(default_factory=frozenset)
    profile_revisions: Mapping[UUID, int] = field(default_factory=dict)
    snapshot_commits: Mapping[UUID, str] = field(default_factory=dict)

    def has_profile(self, profile_id: UUID) -> bool:
        return profile_id in self.profile_ids

    def has_snapshot(self, snapshot_id: UUID | None) -> bool:
        return snapshot_id is None or snapshot_id in self.snapshot_ids

    def profile_revision(self, profile_id: UUID) -> int | None:
        return self.profile_revisions.get(profile_id)

    def snapshot_commit(self, snapshot_id: UUID | None) -> str | None:
        if snapshot_id is None:
            return None
        return self.snapshot_commits.get(snapshot_id)


def get_object_store() -> ObjectStore:
    return InMemoryObjectStore()


def get_db() -> Iterator[DatabaseSession | None]:
    url = database_url_from_env()
    if not url:
        yield None
        return
    session = DatabaseSession(get_pool(url))
    try:
        yield session
    finally:
        session.close()


def get_uow(db: Annotated[DatabaseSession | None, Depends(get_db)] = None) -> UnitOfWork:
    if db is None:
        return InMemoryUnitOfWork()
    from schemadrift.infrastructure.persistence import PostgresUnitOfWork

    return PostgresUnitOfWork(db)


def get_analysis_repo(
    db: Annotated[DatabaseSession | None, Depends(get_db)] = None,
) -> AnalysisRunRepository:
    if db is None:
        return InMemoryAnalysisRepository()
    from schemadrift.infrastructure.persistence import PostgresAnalysisRepository

    return PostgresAnalysisRepository(db)


def get_parser() -> DefaultParser:
    return DefaultParser()


def get_finding_repo(
    db: Annotated[DatabaseSession | None, Depends(get_db)] = None,
) -> FindingRepository:
    if db is None:
        return InMemoryFindingRepository()
    from schemadrift.infrastructure.persistence import PostgresFindingRepository

    return PostgresFindingRepository(db)


def get_evidence_repo(
    db: Annotated[DatabaseSession | None, Depends(get_db)] = None,
) -> EvidenceRepository:
    if db is None:
        return InMemoryEvidenceRepository()
    from schemadrift.infrastructure.persistence import PostgresEvidenceRepository

    return PostgresEvidenceRepository(db)


def get_reference_directory(
    request: Request,
    db: Annotated[DatabaseSession | None, Depends(get_db)] = None,
) -> ReferenceDirectory:
    tenant_id = getattr(request.state, "tenant_id", None)
    if db is not None and tenant_id:
        from schemadrift.infrastructure.persistence import fetch_reference_ids

        profiles, snapshots = fetch_reference_ids(db, UUID(str(tenant_id)))
        return ReferenceDirectory(profile_ids=profiles, snapshot_ids=snapshots)
    return _env_reference_directory()


def _env_reference_directory() -> ReferenceDirectory:
    raw_profiles = os.environ.get("SCHEMADRIFT_PROFILE_IDS", "")
    raw_snapshots = os.environ.get("SCHEMADRIFT_SNAPSHOT_IDS", "")

    def parse(raw: str) -> frozenset[UUID]:
        ids: set[UUID] = set()
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                ids.add(UUID(part))
            except ValueError:
                continue
        return frozenset(ids)

    return ReferenceDirectory(profile_ids=parse(raw_profiles), snapshot_ids=parse(raw_snapshots))


_APPROVAL_STORE = InMemoryApprovalStore()


def get_approval_store(
    db: Annotated[DatabaseSession | None, Depends(get_db)] = None,
) -> ApprovalStore:
    if db is None:
        return _APPROVAL_STORE
    from schemadrift.infrastructure.persistence import PostgresApprovalStore

    return PostgresApprovalStore(db)


class InMemoryIdempotencyStore:
    """Maps a client idempotency key to the analysis it created (per tenant)."""

    def __init__(self) -> None:
        self._keys: dict[tuple[UUID, str], UUID] = {}

    def get(self, tenant_id: UUID, key: str) -> UUID | None:
        return self._keys.get((tenant_id, key))

    def put(self, tenant_id: UUID, key: str, analysis_id: UUID) -> None:
        self._keys[(tenant_id, key)] = analysis_id


class InMemoryAuditRefStore:
    """Append-only per-analysis audit reference list (FR-040, T124)."""

    def __init__(self) -> None:
        self._refs: dict[tuple[UUID, UUID], list[str]] = {}

    def add(self, tenant_id: UUID, analysis_id: UUID, ref: str) -> None:
        self._refs.setdefault((tenant_id, analysis_id), []).append(ref)

    def list(self, tenant_id: UUID, analysis_id: UUID) -> tuple[str, ...]:
        return tuple(self._refs.get((tenant_id, analysis_id), ()))


def get_idempotency_store() -> InMemoryIdempotencyStore:
    return InMemoryIdempotencyStore()


def get_audit_ref_store() -> InMemoryAuditRefStore:
    return InMemoryAuditRefStore()


def get_notifier() -> Notifier:
    return build_notifier()


class InMemorySandboxRunner:
    """Deterministic fake sandbox runner; the real backend is an adapter (ADR-0006)."""

    def run(
        self,
        *,
        tenant_id: UUID,
        analysis_id: UUID,
        proposal_id: UUID | None,
        fixture_id: str,
        postgres_image_digest: str,
        resource_limits: Mapping[str, Any],
        action_type: str,
    ) -> Any:
        from schemadrift.agent.sandbox_flow import SandboxResult

        return SandboxResult(
            status="succeeded",
            plan={"fixture_id": fixture_id, "action_type": action_type},
            environment_fingerprint={"postgres_image_digest": postgres_image_digest},
        )


def get_sandbox_runner() -> InMemorySandboxRunner:
    return InMemorySandboxRunner()
