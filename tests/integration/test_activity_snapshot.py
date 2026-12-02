from __future__ import annotations

from datetime import UTC, datetime, timedelta

from schemadrift_mcp.tools import activity
from schemadrift_mcp.tools.activity import (
    ActivitySnapshot,
    inspect_activity_snapshot,
)
from schemadrift_mcp.tools.inspector import TargetProfile

_ACTIVITY_ROW = (
    4242,
    "app",
    "active",
    "Client",
    None,
    datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
    datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
    "client backend",
    "schemadrift",
)
_LOCK_ROW = ("relation", "AccessShareLock", True, 4242, "public", "orders")


def _profile() -> TargetProfile:
    return TargetProfile(
        host="db.example.com",
        port=5432,
        dbname="appdb",
        secret_ref="secret-ref",
        allowed_schemas=("public",),
        server_version="18.7",
    )


class _FakeCursor:
    def __init__(self, responses: list[tuple[str, object]]) -> None:
        self._responses = list(responses)
        self._last: tuple[str, object] = ("one", None)
        self.executed: list[tuple[str, tuple[object, ...] | None]] = []
        self.closed = False
        self.raise_on_execute: Exception | None = None

    def execute(self, query: str, params: tuple[object, ...] | None = None) -> None:
        self.executed.append((query, params))
        if self.raise_on_execute is not None:
            raise self.raise_on_execute
        if self._responses:
            self._last = self._responses.pop(0)

    def fetchall(self) -> list[tuple[object, ...]]:
        value = self._last[1]
        return list(value) if value is not None else []  # type: ignore[arg-type]

    def fetchone(self) -> tuple[object, ...] | None:
        value = self._last[1]
        return value  # type: ignore[return-value]

    def close(self) -> None:
        self.closed = True


class _FakeConnection:
    def __init__(self, responses: list[tuple[str, object]]) -> None:
        self._cursor = _FakeCursor(responses)

    def cursor(self) -> _FakeCursor:
        return self._cursor


def test_returns_point_in_time_snapshot_with_rows() -> None:
    conn = _FakeConnection([("activity", [_ACTIVITY_ROW]), ("locks", [_LOCK_ROW])])
    result = inspect_activity_snapshot(conn, _profile())

    assert isinstance(result, ActivitySnapshot)
    assert result.is_point_in_time is True
    assert result.observed_at.tzinfo is not None
    assert result.observed_at.utcoffset() == timedelta(0)
    assert "point-in-time" in result.note.lower()
    assert "historical telemetry" in result.note.lower()
    assert len(result.rows) == 2
    assert result.rows[0]["record_type"] == "activity"
    assert result.rows[0]["pid"] == 4242
    assert result.rows[1]["record_type"] == "lock"
    assert result.rows[1]["relation_name"] == "orders"
    assert result.limited is False
    assert conn._cursor.closed is True


def test_empty_activity_is_limited_with_note() -> None:
    conn = _FakeConnection([("activity", []), ("locks", [])])
    result = inspect_activity_snapshot(conn, _profile())

    assert result.rows == ()
    assert result.limited is True
    assert result.note
    assert "point-in-time" in result.note.lower()
    assert result.is_point_in_time is True
    assert conn._cursor.closed is True


def test_params_are_bound_not_interpolated() -> None:
    conn = _FakeConnection([("activity", [_ACTIVITY_ROW]), ("locks", [])])
    inspect_activity_snapshot(conn, _profile())

    activity_query, activity_params = conn._cursor.executed[0]
    assert activity_query == activity._ACTIVITY_QUERY
    assert activity_params == ("appdb", activity._DEFAULT_MAX_ROWS)
    assert "appdb" not in activity_query

    lock_query, lock_params = conn._cursor.executed[1]
    assert lock_query == activity._LOCKS_QUERY
    assert lock_params == ("appdb", activity._DEFAULT_MAX_ROWS)
    assert "appdb" not in lock_query


def test_retryable_constant_is_false() -> None:
    assert activity.RETRYABLE is False


def test_public_api_exported() -> None:
    for name in (
        "ActivitySnapshot",
        "RETRYABLE",
        "inspect_activity_snapshot",
    ):
        assert name in activity.__all__
