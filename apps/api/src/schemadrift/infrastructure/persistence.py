"""PostgreSQL persistence adapters (composition root wiring).

Implements the ``analysis_runs`` read/write path used by the API. One
request-scoped connection is shared between the repository and the unit of
work so the tenant GUC (``app.tenant_id``) is set once per request and the
final status flip commits atomically with the insert.
"""

from __future__ import annotations

import atexit
import contextlib
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from schemadrift_core.application.ports.repositories import TenantContext
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

_POOLS: dict[str, ConnectionPool] = {}


def database_url_from_env(env: Mapping[str, str] | None = None) -> str | None:
    source = os.environ if env is None else env
    url = source.get("DATABASE_URL", "").strip()
    return url or None


def get_pool(url: str) -> ConnectionPool:
    pool = _POOLS.get(url)
    if pool is None:
        pool = ConnectionPool(
            url,
            min_size=1,
            max_size=5,
            open=True,
            kwargs={"row_factory": dict_row, "autocommit": False},
        )
        _POOLS[url] = pool
    return pool


@atexit.register
def _close_pools() -> None:
    for pool in _POOLS.values():
        with contextlib.suppress(Exception):
            pool.close(timeout=2.0)


class DatabaseSession:
    """Request-scoped connection wrapper; shares one transaction per request."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool
        self._conn: Any = pool.getconn()
        self.closed = False

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        conn, self._conn = self._conn, None
        with contextlib.suppress(Exception):
            conn.rollback()
        self._pool.putconn(conn)

    @property
    def conn(self) -> Any:
        if self.closed:
            raise RuntimeError("database session is closed")
        return self._conn

    def set_tenant(self, tenant_id: UUID, actor_id: UUID) -> None:
        self.conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
        self.conn.execute("SELECT set_config('app.actor_id', %s, true)", (str(actor_id),))


def _row_to_run(row: Mapping[str, Any]) -> AnalysisRun:
    return AnalysisRun(
        tenant_id=UUID(str(row["tenant_id"])),
        id=UUID(str(row["id"])),
        project_id=UUID(str(row["project_id"])),
        database_profile_id=UUID(str(row["database_profile_id"])),
        repository_snapshot_id=(
            UUID(str(row["repository_snapshot_id"])) if row["repository_snapshot_id"] else None
        ),
        requested_by=UUID(str(row["requested_by"])),
        migration_artifact_ref=str(row["migration_artifact_ref"]),
        migration_sha256=bytes(row["migration_sha256"]),
        parser_version=str(row["parser_version"]),
        rule_set_version=str(row["rule_set_version"]),
        model_config_version=str(row["model_config_version"]),
        postgres_server_version=(
            str(row["postgres_server_version"]) if row["postgres_server_version"] else None
        ),
        thread_id=str(row["thread_id"]),
        status=AnalysisStatus(str(row["status"])),
        created_at=_as_utc(row["created_at"]),
        started_at=_as_utc(row["started_at"]) if row["started_at"] else None,
        completed_at=_as_utc(row["completed_at"]) if row["completed_at"] else None,
        error_code=str(row["error_code"]) if row["error_code"] else None,
        coverage=dict(row["coverage"] or {}),
        runbook_index_version=(
            str(row["runbook_index_version"]) if row.get("runbook_index_version") else None
        ),
        database_profile_revision=(
            int(row["database_profile_revision"])
            if row.get("database_profile_revision") is not None
            else None
        ),
        source_commit=str(row["source_commit"]) if row.get("source_commit") else None,
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


_INSERT_SQL = """
INSERT INTO app.analysis_runs (
    tenant_id, id, project_id, database_profile_id, repository_snapshot_id,
    requested_by, migration_artifact_ref, migration_sha256, parser_version,
    rule_set_version, model_config_version, postgres_server_version, thread_id,
    status, started_at, completed_at, created_at, error_code, coverage,
    runbook_index_version, database_profile_revision, source_commit
) VALUES (
    %(tenant_id)s, %(id)s, %(project_id)s, %(database_profile_id)s, %(repository_snapshot_id)s,
    %(requested_by)s, %(migration_artifact_ref)s, %(migration_sha256)s, %(parser_version)s,
    %(rule_set_version)s, %(model_config_version)s, %(postgres_server_version)s, %(thread_id)s,
    %(status)s, %(started_at)s, %(completed_at)s, %(created_at)s, %(error_code)s, %(coverage)s,
    %(runbook_index_version)s, %(database_profile_revision)s, %(source_commit)s
)
"""

_UPDATEABLE = frozenset(
    {"status", "started_at", "completed_at", "error_code", "postgres_server_version"}
)


class PostgresAnalysisRepository:
    def __init__(self, session: DatabaseSession) -> None:
        self._session = session

    def add(self, run: AnalysisRun) -> None:
        self._session.conn.execute(
            _INSERT_SQL,
            {
                "tenant_id": run.tenant_id,
                "id": run.id,
                "project_id": run.project_id,
                "database_profile_id": run.database_profile_id,
                "repository_snapshot_id": run.repository_snapshot_id,
                "requested_by": run.requested_by,
                "migration_artifact_ref": run.migration_artifact_ref,
                "migration_sha256": run.migration_sha256,
                "parser_version": run.parser_version,
                "rule_set_version": run.rule_set_version,
                "model_config_version": run.model_config_version,
                "postgres_server_version": run.postgres_server_version,
                "thread_id": run.thread_id,
                "status": run.status.value,
                "started_at": run.started_at,
                "completed_at": run.completed_at,
                "created_at": run.created_at,
                "error_code": run.error_code,
                "coverage": Jsonb(dict(run.coverage)),
                "runbook_index_version": run.runbook_index_version,
                "database_profile_revision": run.database_profile_revision,
                "source_commit": run.source_commit,
            },
        )

    def get_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> AnalysisRun | None:
        row = self._session.conn.execute(
            "SELECT * FROM app.analysis_runs WHERE tenant_id = %s AND id = %s",
            (tenant_id, id),
        ).fetchone()
        return _row_to_run(row) if row else None

    def list_by_tenant(
        self, tenant_id: UUID, *, limit: int | None = None, offset: int = 0
    ) -> Sequence[AnalysisRun]:
        limit = 20 if limit is None else max(1, min(limit, 100))
        offset = max(0, offset)
        rows = self._session.conn.execute(
            "SELECT * FROM app.analysis_runs"
            " WHERE tenant_id = %s"
            " ORDER BY created_at DESC, id DESC"
            " LIMIT %s OFFSET %s",
            (tenant_id, limit, offset),
        ).fetchall()
        return [_row_to_run(row) for row in rows]

    def update_by_tenant_and_id(
        self, tenant_id: UUID, id: UUID, **changes: Any
    ) -> AnalysisRun | None:
        _column_sql = {
            "status": "status = %(status)s",
            "started_at": "started_at = %(started_at)s",
            "completed_at": "completed_at = %(completed_at)s",
            "error_code": "error_code = %(error_code)s",
            "postgres_server_version": "postgres_server_version = %(postgres_server_version)s",
        }
        assignments: list[str] = []
        params: dict[str, Any] = {"tenant_id": tenant_id, "id": id}
        for key, value in changes.items():
            if key not in _UPDATEABLE:
                raise ValueError(f"cannot update column {key!r}")
            if key == "status" and isinstance(value, AnalysisStatus):
                value = value.value
            assignments.append(_column_sql[key])
            params[key] = value
        if not assignments:
            return self.get_by_tenant_and_id(tenant_id, id)
        stmt = sql.SQL(
            "UPDATE app.analysis_runs SET {}"
            " WHERE tenant_id = %(tenant_id)s AND id = %(id)s RETURNING *"
        ).format(sql.SQL(", ").join(sql.SQL(fragment) for fragment in assignments))
        row = self._session.conn.execute(stmt, params).fetchone()
        return _row_to_run(row) if row else None

    def delete_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> bool:
        cursor = self._session.conn.execute(
            "DELETE FROM app.analysis_runs WHERE tenant_id = %s AND id = %s",
            (tenant_id, id),
        )
        return bool(cursor.rowcount and cursor.rowcount > 0)


class PostgresUnitOfWork:
    def __init__(self, session: DatabaseSession) -> None:
        self._session = session

    def set_tenant_context(self, context: TenantContext) -> None:
        self._session.set_tenant(context.tenant_id, context.actor_id)

    def clear_tenant_context(self) -> None:
        return None

    async def commit(self) -> None:
        # Inline synchronous completion: the analysis pipeline runs inline in the
        # request path today, so flipping queued -> complete here mirrors the
        # in-memory unit of work used in tests.
        self._session.conn.execute(
            "UPDATE app.analysis_runs"
            " SET status = 'complete',"
            "     started_at = COALESCE(started_at, now()),"
            "     completed_at = COALESCE(completed_at, now())"
            " WHERE status = 'queued'"
        )
        self._session.conn.commit()

    async def rollback(self) -> None:
        self._session.conn.rollback()


def fetch_reference_ids(
    session: DatabaseSession, tenant_id: UUID
) -> tuple[frozenset[UUID], frozenset[UUID]]:
    """Return (active profile ids, ready snapshot ids) for the tenant."""
    with session.conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM app.database_connection_profiles"
            " WHERE tenant_id = %s AND status = 'active'",
            (tenant_id,),
        )
        profiles = frozenset(UUID(str(row["id"])) for row in cur.fetchall())
        cur.execute(
            "SELECT id FROM app.repository_snapshots"
            " WHERE tenant_id = %s AND ingest_status = 'ready'",
            (tenant_id,),
        )
        snapshots = frozenset(UUID(str(row["id"])) for row in cur.fetchall())
    return profiles, snapshots
