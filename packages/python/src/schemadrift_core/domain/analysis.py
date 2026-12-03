from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

_ZERO = timedelta(0)


class AnalysisStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PARTIAL = "partial"
    COMPLETE = "complete"
    AWAITING_APPROVAL = "awaiting_approval"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ArtifactKind(StrEnum):
    MIGRATION_SQL = "migration_sql"
    REPO_MANIFEST = "repo_manifest"
    REPORT_JSON = "report_json"
    SANDBOX_LOG = "sandbox_log"
    PLAN_JSON = "plan_json"


class RedactionState(StrEnum):
    NOT_REQUIRED = "not_required"
    REDACTED = "redacted"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


def _require_utc(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) != _ZERO:
        raise ValueError(f"{field} must be timezone-aware UTC")


@dataclass(frozen=True, slots=True)
class AnalysisRun:
    tenant_id: UUID
    id: UUID
    project_id: UUID
    database_profile_id: UUID
    repository_snapshot_id: UUID | None
    requested_by: UUID
    migration_artifact_ref: str
    migration_sha256: bytes
    parser_version: str
    rule_set_version: str
    model_config_version: str
    postgres_server_version: str | None
    thread_id: str
    status: AnalysisStatus
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    error_code: str | None
    coverage: Mapping[str, Any]
    runbook_index_version: str | None = None
    database_profile_revision: int | None = None
    source_commit: str | None = None

    def __post_init__(self) -> None:
        expected_thread = f"{self.tenant_id}:{self.id}"
        if self.thread_id != expected_thread:
            raise ValueError(f"thread_id {self.thread_id!r} does not match {expected_thread!r}")
        _require_utc(self.created_at, "created_at")
        if self.started_at is not None:
            _require_utc(self.started_at, "started_at")
        if self.completed_at is not None:
            _require_utc(self.completed_at, "completed_at")


@dataclass(frozen=True, slots=True)
class AnalysisArtifact:
    tenant_id: UUID
    id: UUID
    analysis_id: UUID
    artifact_kind: ArtifactKind
    object_ref: str
    sha256: bytes
    byte_size: int
    content_type: str
    redaction_state: RedactionState
    created_at: datetime

    def __post_init__(self) -> None:
        if self.byte_size < 0:
            raise ValueError(f"byte_size must be non-negative, got {self.byte_size}")


__all__ = [
    "AnalysisArtifact",
    "AnalysisRun",
    "AnalysisStatus",
    "ArtifactKind",
    "RedactionState",
]
