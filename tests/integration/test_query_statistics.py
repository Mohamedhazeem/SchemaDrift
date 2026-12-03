from __future__ import annotations

from datetime import UTC, datetime

import pytest

from schemadrift_mcp.tools import statistics
from schemadrift_mcp.tools.inspector import TargetProfile
from schemadrift_mcp.tools.statistics import (
    QueryStatistics,
    QueryStatsCoverage,
    inspect_query_statistics,
)

_RESET = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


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


def test_returns_rows_with_cumulative_coverage() -> None:
    conn = _FakeConnection(
        [
            ("all", [(10, 500, 12.5, 3, 7), (4, 20, 1.0, 0, 2)]),
            ("one", (5, _RESET)),
        ]
    )
    result = inspect_query_statistics(conn, _profile(), {"max_rows": 50})

    assert isinstance(result, QueryStatistics)
    assert isinstance(result.coverage, QueryStatsCoverage)
    assert len(result.rows) == 2
    assert result.rows[0]["calls"] == 10
    assert result.rows[0]["total_exec_time"] == 12.5
    assert result.coverage.collected_at.tzinfo is not None
    assert result.coverage.is_cumulative is True
    assert result.coverage.window is None
    assert result.coverage.extension_status == "enabled"
    assert result.coverage.visibility == "visible"
    assert result.limited is False
    assert conn._cursor.closed is True


def test_missing_extension_is_limited_not_unused() -> None:
    conn = _FakeConnection([])
    conn._cursor.raise_on_execute = Exception('relation "pg_stat_statements" does not exist')
    result = inspect_query_statistics(conn, _profile(), {"max_rows": 50})

    assert result.rows == ()
    assert result.limited is True
    assert result.coverage.extension_status
    assert result.coverage.visibility
    assert "unused" not in result.coverage.extension_status.lower()
    assert "unused" not in result.coverage.visibility.lower()
    assert result.coverage.is_cumulative is True
    assert result.coverage.window is None


def test_bound_limit_passed_as_param() -> None:
    conn = _FakeConnection([("all", [(1, 1, 0.1, 0, 0)]), ("one", (0, None))])
    inspect_query_statistics(conn, _profile(), {"max_rows": 7})

    query, params = conn._cursor.executed[0]
    assert query == statistics._QUERY_STATS_QUERY
    assert params == ("appdb", 7)
    assert "7" not in query


def test_reset_time_and_deallocations_surfaced() -> None:
    conn = _FakeConnection([("all", [(1, 1, 0.1, 0, 0)]), ("one", (42, _RESET))])
    result = inspect_query_statistics(conn, _profile(), {"max_rows": 10})

    assert result.coverage.reset_time == _RESET
    assert result.coverage.deallocations == 42


def test_new_public_api_names_exported() -> None:
    for name in (
        "QueryStatistics",
        "QueryStatsCoverage",
        "inspect_query_statistics",
    ):
        assert name in statistics.__all__


def test_existing_public_api_preserved() -> None:
    for name in (
        "Connection",
        "CountKind",
        "FullScanForbiddenError",
        "InvalidIdentifierError",
        "RowCount",
        "estimate_row_count",
        "exact_row_count",
    ):
        assert name in statistics.__all__


def test_invalid_limit_rejected() -> None:
    conn = _FakeConnection([])
    with pytest.raises(ValueError):
        inspect_query_statistics(conn, _profile(), {"max_rows": 0})
    assert conn._cursor.executed == []
