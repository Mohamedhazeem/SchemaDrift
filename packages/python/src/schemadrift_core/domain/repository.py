from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

_ZERO = timedelta(0)


class RepositoryProvider(StrEnum):
    GITHUB_APP = "github_app"
    ZIP_UPLOAD = "zip_upload"
    SAMPLE_FIXTURE = "sample_fixture"


class IngestStatus(StrEnum):
    QUEUED = "queued"
    READY = "ready"
    PARTIAL = "partial"
    FAILED = "failed"


class RepoRedactionState(StrEnum):
    CLEAN = "clean"
    REDACTED = "redacted"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class SymbolKind(StrEnum):
    TABLE = "table"
    COLUMN = "column"
    INDEX = "index"
    CONSTRAINT = "constraint"
    ORM_FIELD = "orm_field"
    SQL_REFERENCE = "sql_reference"
    UNKNOWN = "unknown"


class MatchEngine(StrEnum):
    EXACT_SYMBOL = "exact_symbol"
    AST_DERIVED = "ast_derived"
    LEXICAL = "lexical"
    ORM_METADATA = "orm_metadata"
    UNKNOWN = "unknown"


def _require_utc(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) != _ZERO:
        raise ValueError(f"{field} must be timezone-aware UTC")


def _require_line_range(line_start: int, line_end: int) -> None:
    if line_start <= 0:
        raise ValueError(f"line_start must be positive, got {line_start}")
    if line_end < line_start:
        raise ValueError(f"line_end {line_end} must be >= line_start {line_start}")


def _require_relative_path(path: str) -> None:
    if not path:
        raise ValueError("path must be non-empty")
    if path.startswith("/"):
        raise ValueError(f"path must be relative, got {path!r}")
    if ".." in path.split("/"):
        raise ValueError(f"path must not contain '..' segments, got {path!r}")


@dataclass(frozen=True, slots=True)
class RepositoryObject:
    tenant_id: UUID
    id: UUID
    repository_snapshot_id: UUID
    repository_file_id: UUID
    symbol_kind: SymbolKind
    schema_name: str | None
    relation_name: str | None
    column_name: str | None
    normalized_symbol: str
    line_start: int
    line_end: int
    match_engine: MatchEngine
    content_hash: bytes
    created_at: datetime

    def __post_init__(self) -> None:
        _require_utc(self.created_at, "created_at")
        _require_line_range(self.line_start, self.line_end)
        if not self.normalized_symbol:
            raise ValueError("normalized_symbol must be non-empty")
        if not self.content_hash:
            raise ValueError("content_hash must be non-empty")


@dataclass(frozen=True, slots=True)
class RepositoryReference:
    tenant_id: UUID
    id: UUID
    analysis_id: UUID
    repository_object_id: UUID
    repository_snapshot_id: UUID
    commit_sha: str
    path: str
    line_start: int
    line_end: int
    match_type: MatchEngine
    snippet_hash: bytes
    created_at: datetime

    def __post_init__(self) -> None:
        _require_utc(self.created_at, "created_at")
        _require_relative_path(self.path)
        _require_line_range(self.line_start, self.line_end)
        if not self.commit_sha:
            raise ValueError("commit_sha must be non-empty")
        if not self.snippet_hash:
            raise ValueError("snippet_hash must be non-empty")


__all__ = [
    "IngestStatus",
    "MatchEngine",
    "RepoRedactionState",
    "RepositoryObject",
    "RepositoryProvider",
    "RepositoryReference",
    "SymbolKind",
]
