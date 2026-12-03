from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from schemadrift_core.domain.repository import MatchEngine
from schemadrift_mcp.tools.repository_indexer import normalize_identifier

_SYMBOL_SEARCH_QUERY = (
    "SELECT f.path, s.line_start, s.line_end, s.match_engine, s.snippet_hash "
    "FROM app.repository_symbols s "
    "JOIN app.repository_files f "
    "ON f.tenant_id = s.tenant_id AND f.id = s.repository_file_id "
    "WHERE s.tenant_id = %s AND s.repository_snapshot_id = %s "
    "AND s.normalized_symbol = ANY(%s) "
    "ORDER BY f.path, s.line_start "
    "LIMIT %s"
)

_NO_REFERENCE_COVERAGE = "no reference found in the inspected snapshot"


class RepositorySearchError(RuntimeError):
    pass


class ToolAuthorizationFailure(RepositorySearchError):
    pass


class ToolInputRejected(RepositorySearchError):
    pass


@dataclass(frozen=True, slots=True)
class RepositorySnapshotData:
    id: UUID
    tenant_id: UUID
    repository: str
    commit_sha: str
    files: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ToolContext:
    tenant_id: UUID
    analysis_id: UUID


class SearchRepositorySymbolsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    repository_snapshot_id: UUID
    symbols: tuple[str, ...]
    limit: int = Field(50, ge=1, le=200)


class RepositorySymbolReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    repository: str
    commit: str
    path: str
    line_start: int
    line_end: int
    match_type: str
    snippet_hash: str


class SearchRepositorySymbolsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    references: tuple[RepositorySymbolReference, ...]
    coverage: str
    truncated: bool
    no_reference: bool


class _Cursor(Protocol):
    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None: ...

    def fetchall(self) -> list[tuple[Any, ...]]: ...

    def close(self) -> None: ...


class Connection(Protocol):
    def cursor(self) -> _Cursor: ...


def _coerce_match(value: object) -> str:
    try:
        return MatchEngine(str(value)).value
    except ValueError:
        return MatchEngine.UNKNOWN.value


def _hex(value: object) -> str:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).hex()
    return str(value)


def _coverage(snapshot: RepositorySnapshotData, symbol_count: int, reference_count: int) -> str:
    commit = snapshot.commit_sha[:12]
    if reference_count == 0:
        return (
            f"{_NO_REFERENCE_COVERAGE} {snapshot.repository}@{commit}; "
            f"coverage: {len(snapshot.files)} file(s), {symbol_count} symbol(s) searched"
        )
    return (
        f"{reference_count} reference(s) in {snapshot.repository}@{commit}; "
        f"coverage: {len(snapshot.files)} file(s), {symbol_count} symbol(s) searched"
    )


def search_repository_symbols(
    conn: Connection,
    snapshot: RepositorySnapshotData,
    symbols: tuple[str, ...],
    *,
    tenant_id: UUID,
    limit: int,
) -> SearchRepositorySymbolsOutput:
    normalized: list[str] = []
    for symbol in symbols:
        candidate = normalize_identifier(symbol)
        if candidate and candidate not in normalized:
            normalized.append(candidate)
    cursor = conn.cursor()
    try:
        cursor.execute(_SYMBOL_SEARCH_QUERY, (tenant_id, snapshot.id, tuple(normalized), limit))
        rows = list(cursor.fetchall())
    finally:
        cursor.close()
    references: list[RepositorySymbolReference] = []
    for row in rows:
        path, line_start, line_end, match_engine, snippet_hash = row
        references.append(
            RepositorySymbolReference(
                repository=snapshot.repository,
                commit=snapshot.commit_sha,
                path=str(path),
                line_start=int(line_start),
                line_end=int(line_end),
                match_type=_coerce_match(match_engine),
                snippet_hash=_hex(snippet_hash),
            )
        )
    truncated = len(references) >= limit
    return SearchRepositorySymbolsOutput(
        references=tuple(references),
        coverage=_coverage(snapshot, len(normalized), len(references)),
        truncated=truncated,
        no_reference=not references,
    )


def execute_search_repository_symbols(
    conn: Connection,
    snapshot: RepositorySnapshotData,
    raw: Mapping[str, object],
    context: ToolContext,
    binding: ToolContext,
) -> SearchRepositorySymbolsOutput:
    try:
        payload = SearchRepositorySymbolsInput.model_validate(raw)
    except ValidationError as exc:
        raise ToolInputRejected(str(exc)) from exc
    if context.tenant_id != binding.tenant_id or context.analysis_id != binding.analysis_id:
        raise ToolAuthorizationFailure("tenant/analysis context mismatch")
    if snapshot.tenant_id != binding.tenant_id:
        raise ToolAuthorizationFailure("snapshot tenant mismatch")
    if payload.repository_snapshot_id != snapshot.id:
        raise ToolAuthorizationFailure("snapshot id mismatch")
    return search_repository_symbols(
        conn,
        snapshot,
        payload.symbols,
        tenant_id=binding.tenant_id,
        limit=payload.limit,
    )
