from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from schemadrift_core.domain.repository import MatchEngine
from schemadrift_mcp.registry.manifest import compute_description_hash

TOOL_NAME = "search_repository_symbols"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = (
    "Search a pinned repository snapshot for exact, AST-derived, lexical, and ORM "
    "symbol references; reports match type and coverage."
)
TOOL_TIER = 1
TOOL_SCOPE = "repo:contents:read"
TOOL_TIMEOUT_SECONDS = 30.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "transient"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)

MAX_FILES = 1000
MAX_BYTES = 1_048_576
MAX_SYMBOLS_PER_FILE = 500

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ORM_CALLABLES = frozenset({"Column", "Field", "field"})
_ORM_NAME_KEYWORDS = frozenset({"name", "db_column", "column_name", "field_name"})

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
class SymbolOccurrence:
    path: str
    line_start: int
    line_end: int
    match_engine: MatchEngine


@dataclass(frozen=True, slots=True)
class SymbolIndex:
    entries: Mapping[str, tuple[SymbolOccurrence, ...]]
    files_indexed: int
    files_skipped: int
    truncated: bool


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


def normalize_identifier(symbol: str) -> str:
    parts = symbol.split(".")
    normalized: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == '"' and part[-1] == '"':
            normalized.append(part[1:-1].replace('""', '"'))
        else:
            normalized.append(part.lower())
    return ".".join(normalized)


def _line_end(node: ast.AST, line_start: int) -> int:
    end = getattr(node, "end_lineno", None)
    return end if isinstance(end, int) and end >= line_start else line_start


def _add(
    results: list[tuple[str, SymbolOccurrence]],
    symbol: str,
    path: str,
    line_start: int,
    line_end: int,
    engine: MatchEngine,
) -> None:
    if len(results) >= MAX_SYMBOLS_PER_FILE:
        return
    normalized = normalize_identifier(symbol)
    if not normalized:
        return
    results.append((normalized, SymbolOccurrence(path, line_start, line_end, engine)))


def _index_orm_call(results: list[tuple[str, SymbolOccurrence]], node: ast.Call, path: str) -> None:
    func = node.func
    if isinstance(func, ast.Name):
        if func.id not in _ORM_CALLABLES:
            return
    elif isinstance(func, ast.Attribute):
        if func.attr not in _ORM_CALLABLES:
            return
    else:
        return
    line_start = node.lineno
    line_end = _line_end(node, line_start)
    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        _add(results, node.args[0].value, path, line_start, line_end, MatchEngine.ORM_METADATA)
    for keyword in node.keywords:
        if keyword.arg not in _ORM_NAME_KEYWORDS:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            _add(results, value.value, path, line_start, line_end, MatchEngine.ORM_METADATA)


def _index_python(path: str, content: str) -> list[tuple[str, SymbolOccurrence]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return _index_lexical(path, content)
    results: list[tuple[str, SymbolOccurrence]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            line_start = node.lineno
            _add(
                results,
                node.name,
                path,
                line_start,
                _line_end(node, line_start),
                MatchEngine.EXACT_SYMBOL,
            )
        elif isinstance(node, ast.Attribute):
            _add(
                results,
                node.attr,
                path,
                node.lineno,
                _line_end(node, node.lineno),
                MatchEngine.AST_DERIVED,
            )
        elif isinstance(node, ast.Name):
            _add(
                results,
                node.id,
                path,
                node.lineno,
                _line_end(node, node.lineno),
                MatchEngine.AST_DERIVED,
            )
        elif isinstance(node, ast.Call):
            _index_orm_call(results, node, path)
    return results


def _index_lexical(path: str, content: str) -> list[tuple[str, SymbolOccurrence]]:
    results: list[tuple[str, SymbolOccurrence]] = []
    for lineno, line in enumerate(content.splitlines(), start=1):
        for match in _TOKEN.finditer(line):
            _add(results, match.group(0), path, lineno, lineno, MatchEngine.LEXICAL)
    return results


def build_symbol_index(files: Mapping[str, str]) -> SymbolIndex:
    collected: dict[str, list[SymbolOccurrence]] = {}
    files_indexed = 0
    files_skipped = 0
    truncated = False
    for path in sorted(files):
        if files_indexed >= MAX_FILES:
            files_skipped += 1
            truncated = True
            continue
        content = files[path]
        if len(content.encode("utf-8")) > MAX_BYTES:
            files_skipped += 1
            truncated = True
            continue
        files_indexed += 1
        if path.endswith(".py"):
            occurrences = _index_python(path, content)
        else:
            occurrences = _index_lexical(path, content)
        if len(occurrences) >= MAX_SYMBOLS_PER_FILE:
            truncated = True
        for symbol, occurrence in occurrences:
            collected.setdefault(symbol, []).append(occurrence)
    entries: dict[str, tuple[SymbolOccurrence, ...]] = {}
    for symbol in sorted(collected):
        unique = sorted(
            set(collected[symbol]),
            key=lambda occ: (occ.path, occ.line_start, occ.line_end, occ.match_engine.value),
        )
        entries[symbol] = tuple(unique)
    return SymbolIndex(
        entries=entries,
        files_indexed=files_indexed,
        files_skipped=files_skipped,
        truncated=truncated,
    )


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


__all__ = [
    "MAX_BYTES",
    "MAX_FILES",
    "MAX_SYMBOLS_PER_FILE",
    "TOOL_DESCRIPTION",
    "TOOL_DESCRIPTION_HASH",
    "TOOL_NAME",
    "TOOL_OUTPUT_CAP_BYTES",
    "TOOL_RETRYABLE",
    "TOOL_SCOPE",
    "TOOL_TIER",
    "TOOL_TIMEOUT_SECONDS",
    "TOOL_VERSION",
    "Connection",
    "MatchEngine",
    "RepositorySearchError",
    "RepositorySnapshotData",
    "RepositorySymbolReference",
    "SearchRepositorySymbolsInput",
    "SearchRepositorySymbolsOutput",
    "SymbolIndex",
    "SymbolOccurrence",
    "ToolAuthorizationFailure",
    "ToolContext",
    "ToolInputRejected",
    "build_symbol_index",
    "execute_search_repository_symbols",
    "normalize_identifier",
    "search_repository_symbols",
]
