"""Migration artifact persistence (FR-002/003, T030).

Binds a validated upload to durable object storage under a tenant-scoped key and
returns the immutable :class:`AnalysisArtifact` describing it. The object key is
derived solely from the analysis id; the untrusted submitted filename is never
used as a filesystem path (FR-002). The artifact is returned for the router to
persist through the unit of work, which exposes no artifact add/save operation.

This module is application-layer: it depends only on the standard library, the
domain model, and the abstract ports. Concrete storage and persistence adapters
are supplied by the composition root.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from schemadrift_core.application.ports.object_store import ObjectStore
from schemadrift_core.application.ports.repositories import TenantContext, UnitOfWork
from schemadrift_core.domain.analysis import (
    AnalysisArtifact,
    AnalysisRun,
    ArtifactKind,
    RedactionState,
)

_MIGRATION_CONTENT_TYPE = "application/sql"


class UploadedMigrationLike(Protocol):
    """Structural contract for a validated migration upload (T029)."""

    content: bytes
    sha256: bytes
    size: int


def persist_migration(
    uow: UnitOfWork,
    store: ObjectStore,
    ctx: TenantContext,
    run: AnalysisRun,
    up: UploadedMigrationLike,
) -> AnalysisArtifact:
    if run.tenant_id != ctx.tenant_id:
        raise ValueError("tenant context does not match analysis run")
    artifact_key = f"{run.id}/migration.sql"
    ref = store.put_object(
        str(run.tenant_id),
        artifact_key,
        up.content,
        content_type=_MIGRATION_CONTENT_TYPE,
    )
    return AnalysisArtifact(
        tenant_id=run.tenant_id,
        id=uuid4(),
        analysis_id=run.id,
        artifact_kind=ArtifactKind.MIGRATION_SQL,
        object_ref=ref.artifact_key,
        sha256=up.sha256,
        byte_size=up.size,
        content_type=_MIGRATION_CONTENT_TYPE,
        redaction_state=RedactionState.NOT_REQUIRED,
        created_at=datetime.now(UTC),
    )


__all__ = ["UploadedMigrationLike", "persist_migration"]
