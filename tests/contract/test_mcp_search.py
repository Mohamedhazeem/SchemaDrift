from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from schemadrift_mcp.registry.manifest import compute_description_hash
from schemadrift_mcp.tools.repository import (
    TOOL_DESCRIPTION,
    TOOL_DESCRIPTION_HASH,
    TOOL_NAME,
    TOOL_OUTPUT_CAP_BYTES,
    TOOL_RETRYABLE,
    TOOL_SCOPE,
    TOOL_TIER,
    TOOL_TIMEOUT_SECONDS,
    TOOL_VERSION,
    RepositorySnapshotData,
    SearchRepositorySymbolsInput,
    SearchRepositorySymbolsOutput,
    ToolAuthorizationFailure,
    ToolContext,
    ToolInputRejected,
    execute_search_repository_symbols,
    search_repository_symbols,
)

TENANT = UUID("00000000-0000-0000-0000-00000000000a")
ANALYSIS = UUID("00000000-0000-0000-0000-00000000000b")
SNAPSHOT_ID = UUID("00000000-0000-0000-0000-00000000000c")
COMMIT = "a" * 40

_ROW = ("src/app/models.py", 10, 12, "exact_symbol", b"\x11" * 32)


class _FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows
        self.executed: str | None = None
        self.params: tuple[Any, ...] | None = None
        self.closed = False

    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None:
        self.executed = query
        self.params = params

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def close(self) -> None:
        self.closed = True


class _FakeConnection:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows
        self.cursors: list[_FakeCursor] = []

    def cursor(self) -> _FakeCursor:
        cursor = _FakeCursor(self._rows)
        self.cursors.append(cursor)
        return cursor


class _ExplodingConnection:
    def cursor(self) -> Any:
        raise AssertionError("connection must not be used")


def _snapshot() -> RepositorySnapshotData:
    return RepositorySnapshotData(
        id=SNAPSHOT_ID,
        tenant_id=TENANT,
        repository="acme/orders",
        commit_sha=COMMIT,
        files={"src/app/models.py": "x"},
    )


def _context() -> ToolContext:
    return ToolContext(tenant_id=TENANT, analysis_id=ANALYSIS)


def _raw() -> dict[str, object]:
    return {
        "repository_snapshot_id": str(SNAPSHOT_ID),
        "symbols": ["email"],
        "limit": 50,
    }


def test_tool_metadata_is_pinned() -> None:
    assert TOOL_NAME == "search_repository_symbols"
    assert TOOL_VERSION == "1.0.0"
    assert TOOL_TIER == 1
    assert TOOL_SCOPE == "repo:contents:read"
    assert TOOL_RETRYABLE == "transient"
    assert TOOL_TIMEOUT_SECONDS > 0
    assert TOOL_OUTPUT_CAP_BYTES > 0
    assert compute_description_hash(TOOL_DESCRIPTION) == TOOL_DESCRIPTION_HASH


def test_tool_metadata_is_manifest_independent() -> None:
    assert TOOL_NAME == "search_repository_symbols"
    assert TOOL_DESCRIPTION.strip()
    assert len(TOOL_DESCRIPTION_HASH) == 64


def test_tool_input_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        SearchRepositorySymbolsInput.model_validate({**_raw(), "sql": "DROP TABLE orders"})


@pytest.mark.parametrize("field", ["sql", "ddl", "function", "write", "query_text"])
def test_tool_input_rejects_raw_sql_like_args(field: str) -> None:
    with pytest.raises(ValidationError):
        SearchRepositorySymbolsInput.model_validate({**_raw(), field: "DROP TABLE orders"})


def test_tool_input_limit_bounds() -> None:
    with pytest.raises(ValidationError):
        SearchRepositorySymbolsInput.model_validate({**_raw(), "limit": 0})
    with pytest.raises(ValidationError):
        SearchRepositorySymbolsInput.model_validate({**_raw(), "limit": 201})
    assert SearchRepositorySymbolsInput.model_validate({**_raw(), "limit": 1}).limit == 1
    assert SearchRepositorySymbolsInput.model_validate({**_raw(), "limit": 200}).limit == 200


def test_tool_input_default_limit() -> None:
    raw = {**_raw()}
    del raw["limit"]
    assert SearchRepositorySymbolsInput.model_validate(raw).limit == 50


def test_search_returns_references() -> None:
    conn = _FakeConnection([_ROW])
    output = search_repository_symbols(conn, _snapshot(), ("email",), tenant_id=TENANT, limit=50)
    assert isinstance(output, SearchRepositorySymbolsOutput)
    assert output.no_reference is False
    assert output.truncated is False
    assert len(output.references) == 1
    reference = output.references[0]
    assert reference.repository == "acme/orders"
    assert reference.commit == COMMIT
    assert reference.path == "src/app/models.py"
    assert reference.line_start == 10
    assert reference.line_end == 12
    assert reference.match_type == "exact_symbol"
    assert reference.snippet_hash == (b"\x11" * 32).hex()
    cursor = conn.cursors[0]
    assert cursor.params is not None
    assert TENANT in cursor.params
    assert SNAPSHOT_ID in cursor.params


def test_search_no_reference_reports_coverage() -> None:
    output = search_repository_symbols(
        _FakeConnection([]), _snapshot(), ("email",), tenant_id=TENANT, limit=50
    )
    assert output.no_reference is True
    assert output.references == ()
    assert output.truncated is False
    assert "no reference found" in output.coverage
    assert "unused" not in output.coverage


def test_search_truncated_when_limit_reached() -> None:
    rows = [("src/a.py", 1, 1, "lexical", b"\x00" * 4)] * 2
    output = search_repository_symbols(
        _FakeConnection(rows), _snapshot(), ("email",), tenant_id=TENANT, limit=2
    )
    assert output.truncated is True
    assert len(output.references) == 2


def test_search_normalizes_requested_symbols() -> None:
    conn = _FakeConnection([])
    search_repository_symbols(conn, _snapshot(), ("Email",), tenant_id=TENANT, limit=50)
    assert conn.cursors[0].params is not None
    assert ("email",) in conn.cursors[0].params


def test_execute_rejects_raw_sql_before_connect() -> None:
    with pytest.raises(ToolInputRejected):
        execute_search_repository_symbols(
            _ExplodingConnection(),
            _snapshot(),
            {**_raw(), "sql": "DROP TABLE orders"},
            _context(),
            _context(),
        )


def test_execute_tenant_mismatch_fails_closed() -> None:
    other = ToolContext(
        tenant_id=UUID("00000000-0000-0000-0000-0000000000ff"),
        analysis_id=ANALYSIS,
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_search_repository_symbols(
            _ExplodingConnection(), _snapshot(), _raw(), other, _context()
        )


def test_execute_analysis_mismatch_fails_closed() -> None:
    other = ToolContext(
        tenant_id=TENANT,
        analysis_id=UUID("00000000-0000-0000-0000-0000000000ff"),
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_search_repository_symbols(
            _ExplodingConnection(), _snapshot(), _raw(), _context(), other
        )


def test_execute_snapshot_tenant_mismatch_fails_closed() -> None:
    snapshot = RepositorySnapshotData(
        id=SNAPSHOT_ID,
        tenant_id=UUID("00000000-0000-0000-0000-0000000000ff"),
        repository="acme/orders",
        commit_sha=COMMIT,
        files={"src/app/models.py": "x"},
    )
    with pytest.raises(ToolAuthorizationFailure):
        execute_search_repository_symbols(
            _ExplodingConnection(), snapshot, _raw(), _context(), _context()
        )


def test_execute_valid_call_returns_output() -> None:
    output = execute_search_repository_symbols(
        _FakeConnection([_ROW]), _snapshot(), _raw(), _context(), _context()
    )
    assert isinstance(output, SearchRepositorySymbolsOutput)
    assert len(output.references) == 1
    assert output.references[0].match_type == "exact_symbol"
