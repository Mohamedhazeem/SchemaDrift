from __future__ import annotations

import contextlib
from typing import Any

from schemadrift.api.auth_config import PostgresReplayCache


class _FakeCursor:
    def __init__(self, rowcount: int) -> None:
        self.rowcount = rowcount


class _FakeConn:
    def __init__(self, rowcount: int) -> None:
        self._rowcount = rowcount
        self.statements: list[str] = []

    def execute(self, sql: str, params: Any = None) -> _FakeCursor:
        self.statements.append(sql)
        return _FakeCursor(self._rowcount)

    def close(self) -> None:
        return None


class _FakePool:
    def __init__(self, rowcount: int) -> None:
        self._rowcount = rowcount
        self.closed = False
        self.last_conn: _FakeConn | None = None

    def connection(self) -> Any:
        conn = _FakeConn(self._rowcount)
        self.last_conn = conn
        return contextlib.closing(conn)

    def close(self) -> None:
        self.closed = True


def test_first_use_is_recorded() -> None:
    cache = PostgresReplayCache(pool=_FakePool(1))
    assert cache.check_and_record("jti-1", 1_700_000_000.0) is True


def test_replay_is_rejected() -> None:
    cache = PostgresReplayCache(pool=_FakePool(0))
    assert cache.check_and_record("jti-1", 1_700_000_000.0) is False


def test_expired_rows_are_purged_before_insert() -> None:
    pool = _FakePool(1)
    cache = PostgresReplayCache(pool=pool)
    cache.check_and_record("jti-1", 1_700_000_000.0)
    assert pool.last_conn is not None
    assert any("DELETE FROM app.replay_jti" in sql for sql in pool.last_conn.statements)
    assert any("INSERT INTO app.replay_jti" in sql for sql in pool.last_conn.statements)


def test_close_closes_pool() -> None:
    pool = _FakePool(1)
    PostgresReplayCache(pool=pool).close()
    assert pool.closed is True
