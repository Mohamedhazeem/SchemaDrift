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
from schemadrift_core.domain.approval import (
    Approval,
    ApprovalActionType,
    ApprovalDecision,
    ApprovalTier,
    ExecutionStatus,
)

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


def _row_to_approval(row: Mapping[str, Any]) -> Approval:
    return Approval(
        tenant_id=UUID(str(row["tenant_id"])),
        id=UUID(str(row["id"])),
        analysis_id=UUID(str(row["analysis_id"])),
        proposal_id=UUID(str(row["proposal_id"])) if row["proposal_id"] else None,
        action_type=ApprovalActionType(str(row["action_type"])),
        tier=ApprovalTier(int(row["tier"])),
        action_payload=dict(row["action_payload"] or {}),
        action_hash=bytes(row["action_hash"]),
        requested_by=UUID(str(row["requested_by"])),
        decided_by=UUID(str(row["decided_by"])) if row["decided_by"] else None,
        decision=ApprovalDecision(str(row["decision"])),
        requested_at=_as_utc(row["requested_at"]),
        decided_at=_as_utc(row["decided_at"]) if row["decided_at"] else None,
        expires_at=_as_utc(row["expires_at"]),
        idempotency_key=str(row["idempotency_key"]),
        execution_status=ExecutionStatus(str(row["execution_status"])),
        external_resource_id=row["external_resource_id"],
        external_resource_url=row["external_resource_url"],
    )


_APPROVAL_INSERT_SQL = """
INSERT INTO app.approvals (
    tenant_id, id, analysis_id, proposal_id, action_type, tier, action_payload,
    action_hash, requested_by, decided_by, decision, requested_at, decided_at,
    expires_at, idempotency_key, execution_status, external_resource_id,
    external_resource_url
) VALUES (
    %(tenant_id)s, %(id)s, %(analysis_id)s, %(proposal_id)s, %(action_type)s, %(tier)s,
    %(action_payload)s, %(action_hash)s, %(requested_by)s, %(decided_by)s, %(decision)s,
    %(requested_at)s, %(decided_at)s, %(expires_at)s, %(idempotency_key)s,
    %(execution_status)s, %(external_resource_id)s, %(external_resource_url)s
)
ON CONFLICT (tenant_id, id) DO UPDATE SET
    decision = EXCLUDED.decision,
    decided_by = EXCLUDED.decided_by,
    decided_at = EXCLUDED.decided_at,
    execution_status = EXCLUDED.execution_status,
    external_resource_id = EXCLUDED.external_resource_id,
    external_resource_url = EXCLUDED.external_resource_url
"""


class PostgresApprovalStore:
    """Durable approval store backed by app.approvals (T105)."""

    def __init__(self, session: DatabaseSession) -> None:
        self._session = session

    def put(self, approval: Approval) -> None:
        self._session.conn.execute(
            _APPROVAL_INSERT_SQL,
            {
                "tenant_id": approval.tenant_id,
                "id": approval.id,
                "analysis_id": approval.analysis_id,
                "proposal_id": approval.proposal_id,
                "action_type": approval.action_type.value,
                "tier": int(approval.tier),
                "action_payload": Jsonb(dict(approval.action_payload)),
                "action_hash": approval.action_hash,
                "requested_by": approval.requested_by,
                "decided_by": approval.decided_by,
                "decision": approval.decision.value,
                "requested_at": approval.requested_at,
                "decided_at": approval.decided_at,
                "expires_at": approval.expires_at,
                "idempotency_key": approval.idempotency_key,
                "execution_status": approval.execution_status.value,
                "external_resource_id": approval.external_resource_id,
                "external_resource_url": approval.external_resource_url,
            },
        )

    def get(self, tenant_id: UUID, approval_id: UUID) -> Approval | None:
        row = self._session.conn.execute(
            "SELECT * FROM app.approvals WHERE tenant_id = %s AND id = %s",
            (tenant_id, approval_id),
        ).fetchone()
        return _row_to_approval(row) if row else None

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[Approval]:
        rows = self._session.conn.execute(
            "SELECT * FROM app.approvals WHERE tenant_id = %s AND analysis_id = %s"
            " ORDER BY requested_at",
            (tenant_id, analysis_id),
        ).fetchall()
        return [_row_to_approval(row) for row in rows]


_FINDING_INSERT_SQL = """
INSERT INTO app.findings (
    tenant_id, id, analysis_id, rule_id, rule_version, title, severity, confidence,
    status, summary, affected_objects, source_span, recommendation, reversibility,
    evidence_ids, unresolved_assumptions
) VALUES (
    %(tenant_id)s, %(id)s, %(analysis_id)s, %(rule_id)s, %(rule_version)s, %(title)s,
    %(severity)s, %(confidence)s, %(status)s, %(summary)s, %(affected_objects)s,
    %(source_span)s, %(recommendation)s, %(reversibility)s, %(evidence_ids)s,
    %(unresolved_assumptions)s
)
"""

_FINDING_EVIDENCE_SQL = """
INSERT INTO app.finding_evidence (tenant_id, finding_id, evidence_id, relation)
VALUES (%(tenant_id)s, %(finding_id)s, %(evidence_id)s, 'supports')
ON CONFLICT DO NOTHING
"""


def _as_datetime(value: str) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _as_bytes(value: str) -> bytes:
    return bytes.fromhex(str(value))


class PostgresFindingRepository:
    """Append-only finding store backed by app.findings (T126)."""

    def __init__(self, session: DatabaseSession) -> None:
        self._session = session

    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, findings: Sequence[Mapping[str, Any]]
    ) -> None:
        for item in findings:
            self._session.conn.execute(
                _FINDING_INSERT_SQL,
                {
                    "tenant_id": tenant_id,
                    "id": UUID(str(item["id"])),
                    "analysis_id": analysis_id,
                    "rule_id": str(item["rule_id"]),
                    "rule_version": str(item.get("rule_version", "1.0.0")),
                    "title": str(item["title"]),
                    "severity": str(item["severity"]),
                    "confidence": str(item["confidence"]),
                    "status": str(item["status"]),
                    "summary": str(item["summary"]),
                    "affected_objects": Jsonb(list(item.get("affected_objects", []))),
                    "source_span": Jsonb(dict(item["source_span"]))
                    if item.get("source_span")
                    else None,
                    "recommendation": Jsonb(dict(item.get("recommendation", {}))),
                    "reversibility": str(item["reversibility"]),
                    "evidence_ids": Jsonb(list(item.get("evidence_ids", []))),
                    "unresolved_assumptions": Jsonb(list(item.get("unresolved_assumptions", []))),
                },
            )
            for evidence_id in item.get("evidence_ids", []):
                self._session.conn.execute(
                    _FINDING_EVIDENCE_SQL,
                    {
                        "tenant_id": tenant_id,
                        "finding_id": UUID(str(item["id"])),
                        "evidence_id": UUID(str(evidence_id)),
                    },
                )

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[Mapping[str, Any]]:
        rows = self._session.conn.execute(
            "SELECT * FROM app.findings WHERE tenant_id = %s AND analysis_id = %s"
            " ORDER BY created_at",
            (tenant_id, analysis_id),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            evidence_ids = list(row["evidence_ids"] or [])
            if not evidence_ids:
                evidence_rows = self._session.conn.execute(
                    "SELECT evidence_id FROM app.finding_evidence"
                    " WHERE tenant_id = %s AND finding_id = %s",
                    (tenant_id, row["id"]),
                ).fetchall()
                evidence_ids = [str(e["evidence_id"]) for e in evidence_rows]
            result.append(
                {
                    "id": str(row["id"]),
                    "rule_id": str(row["rule_id"]),
                    "title": str(row["title"]),
                    "severity": str(row["severity"]),
                    "confidence": str(row["confidence"]),
                    "status": str(row["status"]),
                    "summary": str(row["summary"]),
                    "affected_objects": list(row["affected_objects"] or []),
                    "source_span": dict(row["source_span"]) if row["source_span"] else None,
                    "evidence_ids": evidence_ids,
                    "recommendation": dict(row["recommendation"] or {}),
                    "reversibility": str(row["reversibility"]),
                    "unresolved_assumptions": list(row["unresolved_assumptions"] or []),
                }
            )
        return result


_EVIDENCE_INSERT_SQL = """
INSERT INTO app.evidence (
    tenant_id, id, analysis_id, evidence_type, source_ref, observed_at, source_version,
    content_hash, redacted_excerpt, structured_value, validity
) VALUES (
    %(tenant_id)s, %(id)s, %(analysis_id)s, %(evidence_type)s, %(source_ref)s,
    %(observed_at)s, %(source_version)s, %(content_hash)s, %(redacted_excerpt)s,
    %(structured_value)s, %(validity)s
)
"""


class PostgresEvidenceRepository:
    """Append-only evidence store backed by app.evidence (T126)."""

    def __init__(self, session: DatabaseSession) -> None:
        self._session = session

    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, evidence: Sequence[Mapping[str, Any]]
    ) -> None:
        for item in evidence:
            self._session.conn.execute(
                _EVIDENCE_INSERT_SQL,
                {
                    "tenant_id": tenant_id,
                    "id": UUID(str(item["id"])),
                    "analysis_id": analysis_id,
                    "evidence_type": str(item["evidence_type"]),
                    "source_ref": Jsonb(dict(item.get("source_ref", {}))),
                    "observed_at": _as_datetime(item["observed_at"]),
                    "source_version": item.get("source_version"),
                    "content_hash": _as_bytes(item["content_hash"]),
                    "redacted_excerpt": item.get("redacted_excerpt"),
                    "structured_value": Jsonb(dict(item.get("structured_value", {}))),
                    "validity": str(item["validity"]),
                },
            )

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[Mapping[str, Any]]:
        rows = self._session.conn.execute(
            "SELECT * FROM app.evidence WHERE tenant_id = %s AND analysis_id = %s"
            " ORDER BY created_at",
            (tenant_id, analysis_id),
        ).fetchall()
        return [
            {
                "id": str(row["id"]),
                "analysis_id": str(row["analysis_id"]),
                "evidence_type": str(row["evidence_type"]),
                "source_ref": dict(row["source_ref"] or {}),
                "observed_at": _as_utc(row["observed_at"]).isoformat(),
                "source_version": row["source_version"],
                "content_hash": bytes(row["content_hash"]).hex(),
                "redacted_excerpt": row["redacted_excerpt"],
                "structured_value": dict(row["structured_value"] or {}),
                "validity": str(row["validity"]),
            }
            for row in rows
        ]
