"""Read-only candidate-plan executor (T068, FR-030/031/037).

The executor applies each :class:`CandidateStatement`'s original ``raw`` bytes
inside a read-only transaction and then captures a plain ``EXPLAIN (FORMAT
JSON)`` plan. It never runs the ANALYZE option and never mutates state: the
connection is a read-only port, verified per statement before any plan is
captured. The spec carries no DSN, credential, or environment variable, and
neither results nor coverage ever include one.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from schemadrift_sandbox.planner import CandidatePlan, CandidateStatement

_SET_READ_ONLY = "SET TRANSACTION READ ONLY"
_SHOW_READ_ONLY = "SHOW transaction_read_only"
_EXPLAIN_TEMPLATE = "EXPLAIN (FORMAT JSON) %s"
_ANALYZE_TOKEN = re.compile(r"\banalyze\b", re.IGNORECASE)
_FORBIDDEN_TOKENS = (
    r"\b(grant|revoke)\b",
    r"\bcreate\s+extension\b",
    r"\b(alter|drop)\s+(role|user|database|system|tablespace)\b",
    r"\bset\s+(role|session\s+authorization)\b",
    r"\b(do|call)\b",
    r"\bcopy\b[\s\S]*\bprogram\b",
    r"\b(dblink|postgres_fdw|lo_import|lo_export|pg_read_file|pg_read_binary_file|pg_ls_dir|pg_logdir_ls)\b",
    r"\b(ftp|https?)://",
)
_FORBIDDEN_PATTERN = re.compile("|".join(_FORBIDDEN_TOKENS), re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    query_id: str
    plan: Mapping[str, Any] | None
    status: str
    error_code: str | None


@dataclass(frozen=True, slots=True)
class SandboxExecution:
    results: tuple[ExecutionResult, ...]
    limited: bool
    coverage: Mapping[str, Any]


class Cursor(Protocol):
    def execute(self, query: str | bytes, params: Sequence[Any] | None = None) -> None: ...

    def fetchone(self) -> tuple[Any, ...] | None: ...


class Connection(Protocol):
    def cursor(self) -> Cursor: ...


def _decode(raw: bytes) -> str | None:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _coerce_plan(row: tuple[Any, ...] | None) -> Mapping[str, Any] | None:
    if not row:
        return None
    value = row[0]
    if isinstance(value, Mapping):
        return value
    return None


def _execute_statement(
    conn: Connection,
    statement: CandidateStatement,
    *,
    read_only: bool,
) -> ExecutionResult:
    query_id = statement.query_id
    query_text = _decode(statement.raw)
    if query_text is None:
        return ExecutionResult(query_id, None, "failed", "INVALID_STATEMENT_ENCODING")
    if _ANALYZE_TOKEN.search(query_text):
        return ExecutionResult(query_id, None, "failed", "ANALYZE_FORBIDDEN")
    if _FORBIDDEN_PATTERN.search(query_text):
        return ExecutionResult(query_id, None, "failed", "UNSAFE_OPERATION")
    cur = conn.cursor()
    try:
        cur.execute(_SET_READ_ONLY)
        if read_only:
            cur.execute(_SHOW_READ_ONLY)
            row = cur.fetchone()
            if row is None or str(row[0]).lower() != "on":
                return ExecutionResult(query_id, None, "failed", "READ_ONLY_NOT_ENFORCED")
        cur.execute(statement.raw)
        cur.execute(_EXPLAIN_TEMPLATE, (query_text,))
        plan = _coerce_plan(cur.fetchone())
    except Exception:
        return ExecutionResult(query_id, None, "failed", "STATEMENT_FAILED")
    return ExecutionResult(query_id, plan, "succeeded", None)


def execute_plan(
    conn_factory: Callable[[], Connection],
    plan: CandidatePlan,
    *,
    read_only: bool = True,
) -> SandboxExecution:
    try:
        conn = conn_factory()
    except Exception:
        return SandboxExecution((), True, {"error": "connection_failed"})
    results = tuple(
        _execute_statement(conn, statement, read_only=read_only) for statement in plan.statements
    )
    limited = any(result.status != "succeeded" for result in results)
    coverage: dict[str, Any] = {
        "plan_id": plan.plan_id,
        "fixture_id": plan.fixture_id,
        "statements": len(results),
        "read_only": True,
        "mode": "plain_explain",
    }
    return SandboxExecution(results, limited, coverage)


__all__ = [
    "Connection",
    "Cursor",
    "ExecutionResult",
    "SandboxExecution",
    "execute_plan",
]
