from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

_IDENTIFIER_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")

_ESTIMATE_QUERY = (
    "SELECT c.reltuples::float8 AS estimate "
    "FROM pg_catalog.pg_class c "
    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = %s AND c.relname = %s"
)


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


class _Cursor(Protocol):
    def execute(self, query: str, params: tuple[str, ...] | None = None) -> None: ...

    def fetchone(self) -> tuple[Any, ...] | None: ...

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


__all__ = [
    "Connection",
    "CountKind",
    "FullScanForbiddenError",
    "InvalidIdentifierError",
    "RowCount",
    "estimate_row_count",
    "exact_row_count",
]
