from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from schemadrift_sandbox.executor import (
    ExecutionResult,
    SandboxExecution,
    execute_plan,
)
from schemadrift_sandbox.planner import CandidatePlan, CandidateStatement
from schemadrift_sandbox.runner import ResourceLimits

_SECRET_DSN = "postgres://app:supersecret@prod-db.internal:5432/app"


def _statement(query_id: str, raw: bytes) -> CandidateStatement:
    return CandidateStatement(
        query_id=query_id,
        node_type="stage",
        raw=raw,
        source_span=None,
    )


def _plan(statements: tuple[CandidateStatement, ...]) -> CandidatePlan:
    return CandidatePlan(
        plan_id="plan-0001",
        statements=statements,
        fixture_id="synthetic_orders_fixture",
        postgres_image_digest="sha256:0123456789abcdef",
        resource_limits=ResourceLimits(),
        coverage={"stage_count": len(statements)},
    )


class _FakeCursor:
    def __init__(self, *, read_only: str = "on", plan: Mapping[str, Any] | None = None) -> None:
        self.calls: list[tuple[Any, Any]] = []
        self._read_only = read_only
        self._plan = dict(plan or {"Node Type": "Seq Scan", "Relation Name": "orders"})
        self._last: tuple[Any, ...] | None = None

    def execute(self, query: Any, params: Any = None) -> None:
        self.calls.append((query, params))
        text = query if isinstance(query, str) else bytes(query).decode("utf-8", "replace")
        head = text.lstrip().upper()
        if head.startswith("SHOW"):
            self._last = (self._read_only,)
        elif head.startswith("EXPLAIN"):
            self._last = (self._plan,)
        else:
            self._last = None

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._last


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _FakeCursor:
        return self._cursor


def _factory(cursor: _FakeCursor) -> Any:
    def factory() -> _FakeConnection:
        return _FakeConnection(cursor)

    return factory


def _explain_calls(cursor: _FakeCursor) -> list[tuple[Any, Any]]:
    return [
        call
        for call in cursor.calls
        if isinstance(call[0], str) and call[0].lstrip().upper().startswith("EXPLAIN")
    ]


def test_read_only_enforced_produces_success() -> None:
    cursor = _FakeCursor(read_only="on")

    execution = execute_plan(_factory(cursor), _plan((_statement("q1", b'{"order":1}'),)))

    assert isinstance(execution, SandboxExecution)
    assert len(execution.results) == 1
    result = execution.results[0]
    assert isinstance(result, ExecutionResult)
    assert result.query_id == "q1"
    assert result.status == "succeeded"
    assert result.error_code is None
    assert result.plan == {"Node Type": "Seq Scan", "Relation Name": "orders"}
    assert execution.limited is False


def test_read_only_not_enforced_is_failure() -> None:
    cursor = _FakeCursor(read_only="off")

    execution = execute_plan(_factory(cursor), _plan((_statement("q1", b'{"order":1}'),)))

    result = execution.results[0]
    assert result.status == "failed"
    assert result.error_code == "READ_ONLY_NOT_ENFORCED"
    assert result.plan is None
    assert execution.limited is True


def test_plain_explain_used_without_analyze_option() -> None:
    cursor = _FakeCursor(read_only="on")
    raw = b'{"order":1}'

    execute_plan(_factory(cursor), _plan((_statement("q1", raw),)))

    calls = _explain_calls(cursor)
    assert calls, "expected a plain EXPLAIN call"
    for template, params in calls:
        assert "ANALYZE" not in str(template).upper()
        assert params is not None
    assert calls[0][1] == (raw.decode("utf-8"),)


def test_analyze_option_is_rejected_before_use() -> None:
    cursor = _FakeCursor(read_only="on")
    bad = _plan((_statement("q1", b'{"name":"analyze"}'),))

    execution = execute_plan(_factory(cursor), bad)

    result = execution.results[0]
    assert result.status == "failed"
    assert result.error_code == "ANALYZE_FORBIDDEN"
    assert _explain_calls(cursor) == []


def test_privileged_operation_is_rejected_before_use() -> None:
    cursor = _FakeCursor(read_only="on")
    bad = _plan((_statement("q1", b'{"name":"grant all on t to x"}'),))

    execution = execute_plan(_factory(cursor), bad)

    result = execution.results[0]
    assert result.status == "failed"
    assert result.error_code == "UNSAFE_OPERATION"
    assert _explain_calls(cursor) == []


def test_original_bytes_are_applied() -> None:
    cursor = _FakeCursor(read_only="on")
    raw = b'{"order":1,"name":"add_column"}'

    execute_plan(_factory(cursor), _plan((_statement("q1", raw),)))

    applied = [call[0] for call in cursor.calls if isinstance(call[0], (bytes, bytearray))]
    assert raw in applied


def test_results_are_ordered_like_statements() -> None:
    cursor = _FakeCursor(read_only="on")
    statements = (
        _statement("q1", b'{"order":1}'),
        _statement("q2", b'{"order":2}'),
        _statement("q3", b'{"order":3}'),
    )

    execution = execute_plan(_factory(cursor), _plan(statements))

    assert tuple(result.query_id for result in execution.results) == ("q1", "q2", "q3")


def test_coverage_is_populated() -> None:
    cursor = _FakeCursor(read_only="on")

    execution = execute_plan(_factory(cursor), _plan((_statement("q1", b'{"order":1}'),)))

    assert isinstance(execution.coverage, Mapping)
    assert execution.coverage
    assert execution.coverage.get("statements") == 1


def test_no_dsn_leaked_in_results_or_coverage() -> None:
    cursor = _FakeCursor(read_only="on")

    execution = execute_plan(_factory(cursor), _plan((_statement("q1", b'{"order":1}'),)))

    assert _SECRET_DSN not in repr(execution.results)
    assert _SECRET_DSN not in repr(execution.coverage)
    assert _SECRET_DSN not in repr(execution)
