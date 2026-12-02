from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from schemadrift_mcp.registry.manifest import compute_description_hash

if TYPE_CHECKING:
    from schemadrift_mcp.tools.inspector import TargetProfile

TOOL_NAME = "inspect_activity_snapshot"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = (
    "Read a point-in-time pg_stat_activity and pg_locks snapshot; not historical telemetry."
)
TOOL_TIER = 1
TOOL_SCOPE = "activity:read"
TOOL_TIMEOUT_SECONDS = 30.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "none"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)

RETRYABLE: bool = False

_ACTIVITY_QUERY = (
    "SELECT a.pid, a.usename, a.state, a.wait_event_type, a.wait_event, "
    "a.query_start, a.state_change, a.backend_type, a.application_name "
    "FROM pg_catalog.pg_stat_activity a "
    "JOIN pg_catalog.pg_database d ON d.oid = a.datid "
    "WHERE d.datname = %s "
    "ORDER BY a.query_start NULLS LAST "
    "LIMIT %s"
)

_LOCKS_QUERY = (
    "SELECT l.locktype, l.mode, l.granted, l.pid, "
    "n.nspname AS schema_name, c.relname AS relation_name "
    "FROM pg_catalog.pg_locks l "
    "LEFT JOIN pg_catalog.pg_class c ON c.oid = l.relation "
    "LEFT JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "JOIN pg_catalog.pg_database d ON d.oid = l.database "
    "WHERE d.datname = %s "
    "LIMIT %s"
)

_ACTIVITY_COLUMNS = (
    "pid",
    "usename",
    "state",
    "wait_event_type",
    "wait_event",
    "query_start",
    "state_change",
    "backend_type",
    "application_name",
)

_LOCKS_COLUMNS = (
    "locktype",
    "mode",
    "granted",
    "pid",
    "schema_name",
    "relation_name",
)

_DEFAULT_MAX_ROWS = 100

_POINT_IN_TIME_NOTE = (
    "point-in-time snapshot of pg_stat_activity and pg_locks; not historical telemetry"
)
_EMPTY_NOTE = (
    "point-in-time snapshot of pg_stat_activity and pg_locks; "
    "no active sessions or locks observed at collection time; "
    "not historical telemetry"
)


@dataclass(frozen=True, slots=True)
class ActivitySnapshot:
    observed_at: datetime
    rows: tuple[Mapping[str, Any], ...]
    is_point_in_time: bool
    limited: bool
    note: str


class ActivitySnapshotOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    observed_at: datetime
    rows: tuple[dict[str, Any], ...]
    is_point_in_time: bool
    limited: bool
    note: str


class InspectActivitySnapshotInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: UUID


class _Cursor(Protocol):
    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None: ...

    def fetchall(self) -> list[tuple[Any, ...]]: ...

    def close(self) -> None: ...


class Connection(Protocol):
    def cursor(self) -> _Cursor: ...


def _read_rows(conn: Connection, template: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    cursor = conn.cursor()
    try:
        cursor.execute(template, params)
        return list(cursor.fetchall())
    finally:
        cursor.close()


def _as_records(
    rows: list[tuple[Any, ...]], columns: tuple[str, ...], record_type: str
) -> list[Mapping[str, Any]]:
    records: list[Mapping[str, Any]] = []
    for row in rows:
        record: dict[str, Any] = {"record_type": record_type}
        record.update(zip(columns, row, strict=False))
        records.append(record)
    return records


def inspect_activity_snapshot(conn: Connection, profile: TargetProfile) -> ActivitySnapshot:
    observed_at = datetime.now(UTC)
    params = (profile.dbname, _DEFAULT_MAX_ROWS)
    activity_rows = _read_rows(conn, _ACTIVITY_QUERY, params)
    lock_rows = _read_rows(conn, _LOCKS_QUERY, params)

    rows = _as_records(activity_rows, _ACTIVITY_COLUMNS, "activity")
    rows.extend(_as_records(lock_rows, _LOCKS_COLUMNS, "lock"))

    limited = not rows
    note = _EMPTY_NOTE if limited else _POINT_IN_TIME_NOTE
    return ActivitySnapshot(
        observed_at=observed_at,
        rows=tuple(rows),
        is_point_in_time=True,
        limited=limited,
        note=note,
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
    "RETRYABLE",
    "ActivitySnapshot",
    "ActivitySnapshotOutput",
    "Connection",
    "InspectActivitySnapshotInput",
    "inspect_activity_snapshot",
]
