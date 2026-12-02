"""Operator-mediated, audited retention purge (FR-045, CON-2, ADR-0001).

Destructive operator CLI. The default is a DRY-RUN that deletes nothing. A real
purge requires explicit ``--tenant``, ``--operator`` and ``--confirm``, a retention
period no longer than the 90-day platform default, and a dedicated purge capability
credential (``SCHEMADRIFT_PURGE_DSN``). It never uses the API, checkpoint,
audit-writer or target-database credentials. Every batch emits an append-only audit
record carrying tenant, operator, counts and content hashes and never secrets or
DSNs. Any unmet precondition fails closed with a non-zero exit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Protocol, runtime_checkable

DEFAULT_RETENTION_DAYS = 90
MAX_RETENTION_DAYS = 90
MIN_RETENTION_DAYS = 1
PURGE_DSN_ENV = "SCHEMADRIFT_PURGE_DSN"
BATCH_SIZE = 500
EXIT_OK = 0
EXIT_BLOCKED = 2
_DELETE_STATEMENT = "DELETE FROM app.retention_rows WHERE tenant_id = %s AND row_id = ANY(%s)"
_SELECT_STATEMENT = (
    "SELECT row_id, tenant_id, created_at, content FROM app.retention_rows WHERE tenant_id = %s"
)
_INSERT_AUDIT_STATEMENT = (
    "INSERT INTO app.audit_events (tenant_id, event_type, metadata, event_at) "
    "VALUES (%s, %s, %s, %s)"
)
_LEGAL_HOLD_STATEMENT = "SELECT EXISTS(SELECT 1 FROM app.legal_holds WHERE tenant_id = %s)"
_EXPORT_STATEMENT = (
    "SELECT EXISTS(SELECT 1 FROM app.data_exports WHERE tenant_id = %s AND complete = true)"
)
_APPROVAL_STATEMENT = (
    "SELECT count(*) FROM app.approvals WHERE tenant_id = %s AND status = 'pending'"
)


class BlockReason(StrEnum):
    RETENTION_TOO_LONG = "retention_too_long"
    LEGAL_HOLD = "legal_hold"
    EXPORT_INCOMPLETE = "export_incomplete"
    DEPENDENT_APPROVALS = "dependent_approvals"
    CREDENTIAL_MISSING = "credential_missing"


@dataclass(frozen=True, slots=True)
class PurgeRow:
    row_id: str
    tenant_id: str
    created_at: datetime
    content: bytes


@dataclass(frozen=True, slots=True)
class PurgeCandidate:
    row_id: str
    tenant_id: str
    created_at: datetime
    content_hash: str


@dataclass(frozen=True, slots=True)
class Preconditions:
    legal_hold: bool
    exports_complete: bool
    dependent_pending_approvals: int


@dataclass(frozen=True, slots=True)
class PurgePlan:
    tenant_id: str
    retention_days: int
    candidates: tuple[PurgeCandidate, ...]
    blockers: tuple[BlockReason, ...]

    @property
    def blocked(self) -> bool:
        return bool(self.blockers)


@dataclass(frozen=True, slots=True)
class PurgeResult:
    tenant_id: str
    operator: str
    dry_run: bool
    selected: int
    deleted: int
    batches: int
    content_hashes: tuple[str, ...]


@runtime_checkable
class PurgeExecutor(Protocol):
    def delete(self, tenant_id: str, row_ids: tuple[str, ...]) -> int: ...


@runtime_checkable
class AuditSink(Protocol):
    def emit(self, record: Mapping[str, object]) -> None: ...


@dataclass(frozen=True, slots=True)
class PurgeDeps:
    load_rows: Callable[[str], Sequence[PurgeRow]]
    load_preconditions: Callable[[str], Preconditions]
    executor_factory: Callable[[str], PurgeExecutor]
    audit_sink_factory: Callable[[str], AuditSink]
    env: Mapping[str, str]
    now: Callable[[], datetime]


def _sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _rfc3339(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def evaluate_preconditions(
    *,
    retention_days: int,
    legal_hold: bool,
    exports_complete: bool,
    dependent_pending_approvals: int,
    credential_present: bool,
) -> tuple[BlockReason, ...]:
    blockers: list[BlockReason] = []
    if retention_days > MAX_RETENTION_DAYS or retention_days < MIN_RETENTION_DAYS:
        blockers.append(BlockReason.RETENTION_TOO_LONG)
    if legal_hold:
        blockers.append(BlockReason.LEGAL_HOLD)
    if not exports_complete:
        blockers.append(BlockReason.EXPORT_INCOMPLETE)
    if dependent_pending_approvals > 0:
        blockers.append(BlockReason.DEPENDENT_APPROVALS)
    if not credential_present:
        blockers.append(BlockReason.CREDENTIAL_MISSING)
    return tuple(blockers)


def select_purge_candidates(
    rows: Sequence[PurgeRow],
    tenant_id: str,
    retention_days: int,
    now: datetime,
) -> tuple[PurgeCandidate, ...]:
    cutoff = now - timedelta(days=retention_days)
    candidates: list[PurgeCandidate] = []
    for row in rows:
        if row.tenant_id != tenant_id:
            continue
        if row.created_at >= cutoff:
            continue
        candidates.append(
            PurgeCandidate(
                row_id=row.row_id,
                tenant_id=row.tenant_id,
                created_at=row.created_at,
                content_hash=_sha256_hex(row.content),
            )
        )
    return tuple(candidates)


def plan_purge(
    rows: Sequence[PurgeRow],
    *,
    tenant_id: str,
    retention_days: int,
    now: datetime,
    legal_hold: bool,
    exports_complete: bool,
    dependent_pending_approvals: int,
    credential_present: bool,
) -> PurgePlan:
    blockers = evaluate_preconditions(
        retention_days=retention_days,
        legal_hold=legal_hold,
        exports_complete=exports_complete,
        dependent_pending_approvals=dependent_pending_approvals,
        credential_present=credential_present,
    )
    if blockers:
        return PurgePlan(
            tenant_id=tenant_id,
            retention_days=retention_days,
            candidates=(),
            blockers=blockers,
        )
    candidates = select_purge_candidates(rows, tenant_id, retention_days, now)
    return PurgePlan(
        tenant_id=tenant_id,
        retention_days=retention_days,
        candidates=candidates,
        blockers=(),
    )


def _batches(candidates: Sequence[PurgeCandidate], size: int) -> list[tuple[PurgeCandidate, ...]]:
    return [tuple(candidates[index : index + size]) for index in range(0, len(candidates), size)]


def purge(
    candidates: Sequence[PurgeCandidate],
    executor: PurgeExecutor | None,
    audit_sink: AuditSink,
    *,
    tenant_id: str,
    operator: str,
    dry_run: bool,
    now: datetime,
) -> PurgeResult:
    batches = _batches(candidates, BATCH_SIZE)
    deleted = 0
    for index, batch in enumerate(batches):
        batch_deleted = 0
        if not dry_run:
            if executor is None:
                raise RuntimeError("purge executor is required when not in dry-run mode")
            batch_deleted = executor.delete(tenant_id, tuple(item.row_id for item in batch))
        deleted += batch_deleted
        audit_sink.emit(
            {
                "event_type": "retention_purge",
                "tenant_id": tenant_id,
                "operator": operator,
                "dry_run": dry_run,
                "batch_index": index,
                "batch_size": len(batch),
                "deleted": batch_deleted,
                "content_hashes": [item.content_hash for item in batch],
                "occurred_at": _rfc3339(now),
            }
        )
    return PurgeResult(
        tenant_id=tenant_id,
        operator=operator,
        dry_run=dry_run,
        selected=len(candidates),
        deleted=deleted,
        batches=len(batches),
        content_hashes=tuple(item.content_hash for item in candidates),
    )


class PsycopgPurgeExecutor:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def delete(self, tenant_id: str, row_ids: tuple[str, ...]) -> int:
        import psycopg

        with psycopg.connect(self._dsn) as connection, connection.cursor() as cursor:
            cursor.execute(_DELETE_STATEMENT, (tenant_id, list(row_ids)))
            return cursor.rowcount


class PsycopgRowLoader:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def __call__(self, tenant_id: str) -> Sequence[PurgeRow]:
        import psycopg

        with psycopg.connect(self._dsn) as connection, connection.cursor() as cursor:
            cursor.execute(_SELECT_STATEMENT, (tenant_id,))
            fetched = cursor.fetchall()
        return tuple(
            PurgeRow(
                row_id=str(row[0]),
                tenant_id=str(row[1]),
                created_at=row[2],
                content=bytes(row[3]),
            )
            for row in fetched
        )


class PsycopgPreconditionLoader:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def __call__(self, tenant_id: str) -> Preconditions:
        import psycopg

        with psycopg.connect(self._dsn) as connection, connection.cursor() as cursor:
            cursor.execute(_LEGAL_HOLD_STATEMENT, (tenant_id,))
            legal_hold = bool(cursor.fetchone()[0])
            cursor.execute(_EXPORT_STATEMENT, (tenant_id,))
            exports_complete = bool(cursor.fetchone()[0])
            cursor.execute(_APPROVAL_STATEMENT, (tenant_id,))
            pending = int(cursor.fetchone()[0])
        return Preconditions(
            legal_hold=legal_hold,
            exports_complete=exports_complete,
            dependent_pending_approvals=pending,
        )


class PsycopgAuditSink:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def emit(self, record: Mapping[str, object]) -> None:
        import psycopg

        metadata = json.dumps(record, sort_keys=True, separators=(",", ":"))
        with psycopg.connect(self._dsn) as connection, connection.cursor() as cursor:
            cursor.execute(
                _INSERT_AUDIT_STATEMENT,
                (record["tenant_id"], record["event_type"], metadata, record["occurred_at"]),
            )


def build_default_deps(env: Mapping[str, str] | None = None) -> PurgeDeps:
    environment = os.environ if env is None else env
    dsn = environment.get(PURGE_DSN_ENV, "")
    return PurgeDeps(
        load_rows=PsycopgRowLoader(dsn),
        load_preconditions=PsycopgPreconditionLoader(dsn),
        executor_factory=PsycopgPurgeExecutor,
        audit_sink_factory=PsycopgAuditSink,
        env=environment,
        now=lambda: datetime.now(UTC),
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="purge_retention",
        description="Operator-mediated retention purge (dry-run by default).",
    )
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--operator", required=True)
    parser.add_argument("--retention-days", type=int, default=DEFAULT_RETENTION_DAYS)
    parser.add_argument("--confirm", action="store_true")
    return parser


def main(argv: list[str] | None = None, deps: PurgeDeps | None = None) -> int:
    args = _build_parser().parse_args(argv)
    active = deps if deps is not None else build_default_deps()
    credential = active.env.get(PURGE_DSN_ENV, "")
    preconditions = active.load_preconditions(args.tenant)
    rows = active.load_rows(args.tenant)
    plan = plan_purge(
        rows,
        tenant_id=args.tenant,
        retention_days=args.retention_days,
        now=active.now(),
        legal_hold=preconditions.legal_hold,
        exports_complete=preconditions.exports_complete,
        dependent_pending_approvals=preconditions.dependent_pending_approvals,
        credential_present=bool(credential),
    )
    if plan.blocked:
        for reason in plan.blockers:
            print(f"BLOCKED: {reason.value}", file=sys.stderr)
        return EXIT_BLOCKED
    dry_run = not args.confirm
    executor = None if dry_run else active.executor_factory(credential)
    sink = active.audit_sink_factory(credential)
    result = purge(
        plan.candidates,
        executor,
        sink,
        tenant_id=args.tenant,
        operator=args.operator,
        dry_run=dry_run,
        now=active.now(),
    )
    mode = "DRY-RUN" if result.dry_run else "PURGE"
    print(
        f"{mode} tenant={result.tenant_id} selected={result.selected} "
        f"deleted={result.deleted} batches={result.batches}"
    )
    return EXIT_OK


__all__ = [
    "AuditSink",
    "BlockReason",
    "DEFAULT_RETENTION_DAYS",
    "MAX_RETENTION_DAYS",
    "PURGE_DSN_ENV",
    "Preconditions",
    "PsycopgAuditSink",
    "PsycopgPreconditionLoader",
    "PsycopgPurgeExecutor",
    "PsycopgRowLoader",
    "PurgeCandidate",
    "PurgeDeps",
    "PurgeExecutor",
    "PurgePlan",
    "PurgeResult",
    "PurgeRow",
    "build_default_deps",
    "evaluate_preconditions",
    "main",
    "plan_purge",
    "purge",
    "select_purge_candidates",
]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
