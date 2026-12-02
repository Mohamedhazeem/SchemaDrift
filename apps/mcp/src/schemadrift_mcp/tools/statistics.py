from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from schemadrift_mcp.registry.manifest import compute_description_hash

if TYPE_CHECKING:
    from schemadrift_mcp.tools.inspector import TargetProfile

TOOL_NAME = "inspect_query_statistics"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = (
    "Read bounded pg_stat_statements query statistics with explicit coverage metadata."
)
TOOL_TIER = 1
TOOL_SCOPE = "statistics:read"
TOOL_TIMEOUT_SECONDS = 30.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "transient"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)

_IDENTIFIER_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")

_ESTIMATE_QUERY = (
    "SELECT c.reltuples::float8 AS estimate "
    "FROM pg_catalog.pg_class c "
    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = %s AND c.relname = %s"
)

_QUERY_STATS_QUERY = (
    "SELECT s.calls, s.rows, s.total_exec_time, s.shared_blks_read, s.shared_blks_hit "
    "FROM pg_catalog.pg_stat_statements s "
    "JOIN pg_catalog.pg_database d ON d.oid = s.dbid "
    "WHERE d.datname = %s "
    "ORDER BY s.total_exec_time DESC "
    "LIMIT %s"
)

_QUERY_STATS_INFO_QUERY = (
    "SELECT dealloc, stats_reset FROM pg_catalog.pg_stat_statements_info LIMIT 1"
)

_QUERY_STATS_COLUMNS = (
    "calls",
    "rows",
    "total_exec_time",
    "shared_blks_read",
    "shared_blks_hit",
)

_DEFAULT_MAX_ROWS = 100
_MAX_ROWS_CAP = 1000


class CountKind(StrEnum):
    EXACT = "exact"
    APPROXIMATE = "approximate"
    UNKNOWN = "unknown"


class FullScanForbiddenError(RuntimeError):
    pass


class InvalidIdentifierError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class RowCount:
    relation: str
    kind: CountKind
    estimate: float | None
    exact: int | None
    limited: bool
    note: str


@dataclass(frozen=True, slots=True)
class QueryStatsCoverage:
    reset_time: datetime | None
    deallocations: int | None
    collected_at: datetime
    visibility: str
    extension_status: str
    is_cumulative: bool
    window: str | None


@dataclass(frozen=True, slots=True)
class QueryStatistics:
    rows: tuple[Mapping[str, Any], ...]
    coverage: QueryStatsCoverage
    limited: bool


class QueryStatsCoverageOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reset_time: datetime | None
    deallocations: int | None
    collected_at: datetime
    visibility: str
    extension_status: str
    is_cumulative: bool
    window: str | None


class QueryStatisticsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rows: tuple[dict[str, Any], ...]
    coverage: QueryStatsCoverageOutput
    limited: bool


class InspectQueryStatisticsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: UUID
    limits: dict[str, int] = Field(default_factory=dict)


class _Cursor(Protocol):
    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None: ...

    def fetchone(self) -> tuple[Any, ...] | None: ...

    def fetchall(self) -> list[tuple[Any, ...]]: ...

    def close(self) -> None: ...


class Connection(Protocol):
    def cursor(self) -> _Cursor: ...


def _validate_identifier(value: str, label: str) -> None:
    if not value or any(ch not in _IDENTIFIER_CHARS for ch in value) or value[0].isdigit():
        raise InvalidIdentifierError(f"invalid {label}: {value!r}")


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def estimate_row_count(conn: Connection, schema: str, relation: str) -> RowCount:
    _validate_identifier(schema, "schema")
    _validate_identifier(relation, "relation")
    qualified = f"{_quote(schema)}.{_quote(relation)}"
    cursor = conn.cursor()
    try:
        cursor.execute(_ESTIMATE_QUERY, (schema, relation))
        row = cursor.fetchone()
    finally:
        cursor.close()

    if row is None or row[0] is None:
        return RowCount(
            relation=qualified,
            kind=CountKind.UNKNOWN,
            estimate=None,
            exact=None,
            limited=True,
            note="catalog estimate unavailable; exact count is unknown",
        )

    estimate = float(row[0])
    if estimate < 0:
        return RowCount(
            relation=qualified,
            kind=CountKind.UNKNOWN,
            estimate=None,
            exact=None,
            limited=True,
            note="relation never analyzed or vacuumed; exact count is unknown",
        )

    return RowCount(
        relation=qualified,
        kind=CountKind.APPROXIMATE,
        estimate=estimate,
        exact=None,
        limited=True,
        note="approximate catalog estimate (pg_class.reltuples); not an exact count",
    )


def exact_row_count(conn: Connection, schema: str, relation: str) -> RowCount:
    del conn, schema, relation
    raise FullScanForbiddenError(
        "exact production row counts require a full table scan and are forbidden"
    )


def _resolve_max_rows(limits: Mapping[str, int]) -> int:
    value = limits.get("max_rows", _DEFAULT_MAX_ROWS)
    if value < 1:
        raise ValueError("max_rows limit must be >= 1")
    return min(value, _MAX_ROWS_CAP)


def _classify_stats_error(exc: Exception) -> tuple[str, str]:
    text = str(exc).lower()
    name = type(exc).__name__.lower()
    if "permission" in text or "denied" in text or "insufficient" in text:
        return "not_visible", "enabled"
    if "does not exist" in text or "pg_stat_statements" in text or "undefined" in name:
        return "not_visible", "missing"
    return "not_visible", "unavailable"


def _read_info(cursor: _Cursor) -> tuple[datetime | None, int | None]:
    try:
        cursor.execute(_QUERY_STATS_INFO_QUERY)
        row = cursor.fetchone()
    except Exception:
        return None, None
    if row is None or len(row) < 2:
        return None, None
    deallocations = None if row[0] is None else int(row[0])
    reset_time = row[1] if isinstance(row[1], datetime) else None
    return reset_time, deallocations


def inspect_query_statistics(
    conn: Connection, profile: TargetProfile, limits: Mapping[str, int]
) -> QueryStatistics:
    max_rows = _resolve_max_rows(limits)
    collected_at = datetime.now(UTC)
    cursor = conn.cursor()
    try:
        try:
            cursor.execute(_QUERY_STATS_QUERY, (profile.dbname, max_rows))
            raw_rows = list(cursor.fetchall())
        except Exception as exc:
            visibility, extension_status = _classify_stats_error(exc)
            return QueryStatistics(
                rows=(),
                coverage=QueryStatsCoverage(
                    reset_time=None,
                    deallocations=None,
                    collected_at=collected_at,
                    visibility=visibility,
                    extension_status=extension_status,
                    is_cumulative=True,
                    window=None,
                ),
                limited=True,
            )
        reset_time, deallocations = _read_info(cursor)
    finally:
        cursor.close()

    rows = tuple(dict(zip(_QUERY_STATS_COLUMNS, row, strict=False)) for row in raw_rows)
    return QueryStatistics(
        rows=rows,
        coverage=QueryStatsCoverage(
            reset_time=reset_time,
            deallocations=deallocations,
            collected_at=collected_at,
            visibility="visible",
            extension_status="enabled",
            is_cumulative=True,
            window=None,
        ),
        limited=not rows,
    )


__all__ = [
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
    "CountKind",
    "FullScanForbiddenError",
    "InspectQueryStatisticsInput",
    "InvalidIdentifierError",
    "QueryStatistics",
    "QueryStatisticsOutput",
    "QueryStatsCoverage",
    "QueryStatsCoverageOutput",
    "RowCount",
    "estimate_row_count",
    "exact_row_count",
    "inspect_query_statistics",
]
