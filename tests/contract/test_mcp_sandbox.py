from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from schemadrift_mcp.registry.manifest import compute_description_hash
from schemadrift_mcp.tools.sandbox import (
    TOOL_DESCRIPTION,
    TOOL_DESCRIPTION_HASH,
    TOOL_NAME,
    TOOL_OUTPUT_CAP_BYTES,
    TOOL_RETRYABLE,
    TOOL_SCOPE,
    TOOL_TIER,
    TOOL_TIMEOUT_SECONDS,
    TOOL_VERSION,
    SandboxPlanInput,
    SandboxPlanOutput,
    ToolAuthorizationFailure,
    ToolContext,
    ToolInputRejected,
    execute_sandbox_plan,
)

TENANT = UUID("00000000-0000-0000-0000-00000000000a")
ANALYSIS = UUID("00000000-0000-0000-0000-00000000000b")
SANDBOX_RUN = UUID("00000000-0000-0000-0000-00000000000c")

_SECRET_DSN = "postgres://app:supersecret@prod-db.internal:5432/app"

_PLAN: dict[str, Any] = {"Node Type": "Seq Scan", "Relation Name": "orders"}


class _FakeBackend:
    def __init__(self) -> None:
        self.created: list[object] = []
        self.applied: list[tuple[str, tuple[bytes, ...]]] = []
        self.explained: list[tuple[str, tuple[str, ...]]] = []
        self.destroyed: list[str] = []
        self._counter = 0

    def create(self, spec: object) -> str:
        self.created.append(spec)
        self._counter += 1
        return f"sandbox-{self._counter}"

    def apply(self, ref: str, statements: Sequence[bytes]) -> None:
        self.applied.append((ref, tuple(statements)))

    def explain(self, ref: str, query_ids: Sequence[str]) -> Mapping[str, Mapping[str, object]]:
        self.explained.append((ref, tuple(query_ids)))
        return {query_id: dict(_PLAN) for query_id in query_ids}

    def destroy(self, ref: str) -> None:
        self.destroyed.append(ref)


class _ExplodingBackend:
    def create(self, spec: object) -> str:
        raise AssertionError("backend must not be used")

    def apply(self, ref: str, statements: Sequence[bytes]) -> None:
        raise AssertionError("backend must not be used")

    def explain(self, ref: str, query_ids: Sequence[str]) -> Mapping[str, Mapping[str, object]]:
        raise AssertionError("backend must not be used")

    def destroy(self, ref: str) -> None:
        raise AssertionError("backend must not be used")


class _FakeCursor:
    def __init__(self, *, read_only: str = "on") -> None:
        self.calls: list[tuple[Any, Any]] = []
        self._read_only = read_only
        self._last: tuple[Any, ...] | None = None

    def execute(self, query: Any, params: Any = None) -> None:
        self.calls.append((query, params))
        text = query if isinstance(query, str) else bytes(query).decode("utf-8", "replace")
        head = text.lstrip().upper()
        if head.startswith("SHOW"):
            self._last = (self._read_only,)
        elif head.startswith("EXPLAIN"):
            self._last = (dict(_PLAN),)
        else:
            self._last = None

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._last


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _FakeCursor:
        return self._cursor


def _conn_factory() -> _FakeConnection:
    return _FakeConnection(_FakeCursor())


def _exploding_conn_factory() -> Any:
    raise AssertionError("connection must not be opened")


def _context() -> ToolContext:
    return ToolContext(tenant_id=TENANT, analysis_id=ANALYSIS)


def _raw() -> dict[str, object]:
    return {
        "analysis_id": str(ANALYSIS),
        "sandbox_run_id": str(SANDBOX_RUN),
        "query_ids": ["q1"],
    }


def test_tool_metadata_is_pinned() -> None:
    assert TOOL_NAME == "sandbox_plan"
    assert TOOL_VERSION == "1.0.0"
    assert TOOL_TIER == 2
    assert TOOL_SCOPE == "sandbox:apply"
    assert TOOL_RETRYABLE == "terminal"
    assert TOOL_TIMEOUT_SECONDS == 600.0
    assert TOOL_OUTPUT_CAP_BYTES > 0
    assert compute_description_hash(TOOL_DESCRIPTION) == TOOL_DESCRIPTION_HASH


def test_tool_input_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        SandboxPlanInput.model_validate({**_raw(), "sql": "DROP TABLE orders"})


@pytest.mark.parametrize("field", ["sql", "ddl", "function", "write", "query_text", "analyze"])
def test_tool_input_rejects_raw_sql_like_args(field: str) -> None:
    with pytest.raises(ValidationError):
        SandboxPlanInput.model_validate({**_raw(), field: "DROP TABLE orders"})


def test_execute_rejects_raw_sql_before_backend() -> None:
    with pytest.raises(ToolInputRejected):
        execute_sandbox_plan(
            _ExplodingBackend(),
            _exploding_conn_factory,
            {**_raw(), "sql": "DROP TABLE orders"},
            _context(),
            _context(),
        )


def test_execute_rejects_analyze_query_id_before_backend() -> None:
    raw = {**_raw(), "query_ids": ["analyze"]}
    with pytest.raises(ToolInputRejected):
        execute_sandbox_plan(
            _ExplodingBackend(),
            _exploding_conn_factory,
            raw,
            _context(),
            _context(),
        )


def test_execute_tenant_mismatch_fails_closed() -> None:
    other = ToolContext(
        tenant_id=UUID("00000000-0000-0000-0000-0000000000ff"),
        analysis_id=ANALYSIS,
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_sandbox_plan(
            _ExplodingBackend(), _exploding_conn_factory, _raw(), other, _context()
        )


def test_execute_analysis_mismatch_fails_closed() -> None:
    other = ToolContext(
        tenant_id=TENANT,
        analysis_id=UUID("00000000-0000-0000-0000-0000000000ff"),
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_sandbox_plan(
            _ExplodingBackend(), _exploding_conn_factory, _raw(), _context(), other
        )


def test_execute_payload_analysis_mismatch_fails_closed() -> None:
    raw = {**_raw(), "analysis_id": str(UUID("00000000-0000-0000-0000-0000000000ff"))}
    with pytest.raises(ToolAuthorizationFailure):
        execute_sandbox_plan(
            _ExplodingBackend(), _exploding_conn_factory, raw, _context(), _context()
        )


def test_execute_valid_call_returns_results() -> None:
    backend = _FakeBackend()

    output = execute_sandbox_plan(backend, _conn_factory, _raw(), _context(), _context())

    assert isinstance(output, SandboxPlanOutput)
    assert output.status == "succeeded"
    assert output.limited is False
    assert isinstance(output.coverage, Mapping)
    assert output.coverage
    assert isinstance(output.sandbox_results, Mapping)
    assert backend.destroyed == ["sandbox-1"]
    assert len(backend.destroyed) == 1


def test_execute_surfaces_environment_fingerprint_and_comparison() -> None:
    backend = _FakeBackend()

    output = execute_sandbox_plan(backend, _conn_factory, _raw(), _context(), _context())

    assert output.coverage["environment_fingerprint"]["fixture_id"]
    comparison = output.coverage["comparison"]
    assert comparison["comparable"] is True
    assert comparison["note"]


def test_execute_does_not_leak_secret() -> None:
    backend = _FakeBackend()

    output = execute_sandbox_plan(backend, _conn_factory, _raw(), _context(), _context())

    assert _SECRET_DSN not in repr(output)
    assert _SECRET_DSN not in repr(backend.created)
    assert _SECRET_DSN not in repr(backend.applied)
    assert _SECRET_DSN not in repr(backend.explained)


def test_output_model_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        SandboxPlanOutput.model_validate(
            {
                "sandbox_results": {},
                "status": "succeeded",
                "limited": False,
                "coverage": {},
                "sql": "DROP TABLE orders",
            }
        )
