from __future__ import annotations

import pytest

from schemadrift_mcp.tools import statistics
from schemadrift_mcp.tools.statistics import (
    CountKind,
    FullScanForbiddenError,
    InvalidIdentifierError,
    estimate_row_count,
    exact_row_count,
)


class _FakeCursor:
    def __init__(self, row: tuple[object, ...] | None) -> None:
        self._row = row
        self.executed: list[tuple[str, tuple[str, ...] | None]] = []
        self.closed = False

    def execute(self, query: str, params: tuple[str, ...] | None = None) -> None:
        self.executed.append((query, params))

    def fetchone(self) -> tuple[object, ...] | None:
        return self._row

    def close(self) -> None:
        self.closed = True


class _FakeConnection:
    def __init__(self, row: tuple[object, ...] | None) -> None:
        self._cursor = _FakeCursor(row)

    def cursor(self) -> _FakeCursor:
        return self._cursor


def test_estimate_returns_approximate_with_bound_params() -> None:
    conn = _FakeConnection((1234.0,))
    result = estimate_row_count(conn, "public", "orders")
    assert result.kind is CountKind.APPROXIMATE
    assert result.estimate == 1234.0
    assert result.exact is None
    assert result.limited is True
    assert result.relation == '"public"."orders"'
    query, params = conn._cursor.executed[0]
    assert query == statistics._ESTIMATE_QUERY
    assert params == ("public", "orders")
    assert conn._cursor.closed is True


def test_estimate_unknown_when_row_missing() -> None:
    conn = _FakeConnection(None)
    result = estimate_row_count(conn, "public", "missing")
    assert result.kind is CountKind.UNKNOWN
    assert result.estimate is None
    assert result.exact is None
    assert result.limited is True


def test_estimate_unknown_when_value_none() -> None:
    conn = _FakeConnection((None,))
    result = estimate_row_count(conn, "public", "orders")
    assert result.kind is CountKind.UNKNOWN
    assert result.estimate is None


def test_estimate_unknown_when_reltuples_negative() -> None:
    conn = _FakeConnection((-1.0,))
    result = estimate_row_count(conn, "public", "orders")
    assert result.kind is CountKind.UNKNOWN
    assert result.estimate is None
    assert result.exact is None
    assert result.limited is True


def test_exact_row_count_is_forbidden_without_scanning() -> None:
    conn = _FakeConnection((1.0,))
    with pytest.raises(FullScanForbiddenError):
        exact_row_count(conn, "public", "orders")
    assert conn._cursor.executed == []


@pytest.mark.parametrize(
    "bad",
    ["", "1abc", "a b", "a-b", 'a"b', "a;b", "a.b", "café", "a$b", "a\nb"],
)
def test_invalid_identifiers_rejected(bad: str) -> None:
    conn = _FakeConnection((1.0,))
    with pytest.raises(InvalidIdentifierError):
        estimate_row_count(conn, bad, "orders")
    with pytest.raises(InvalidIdentifierError):
        estimate_row_count(conn, "public", bad)
    assert conn._cursor.executed == []


def test_valid_identifiers_are_quoted() -> None:
    conn = _FakeConnection((5.0,))
    result = estimate_row_count(conn, "app_1", "_orders")
    assert result.kind is CountKind.APPROXIMATE
    assert result.relation == '"app_1"."_orders"'


def test_public_api_is_preserved() -> None:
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
