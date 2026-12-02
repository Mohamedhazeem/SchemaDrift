from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from schemadrift_mcp.registry.manifest import compute_description_hash
from schemadrift_mcp.tools import runbooks
from schemadrift_mcp.tools.runbooks import (
    TOOL_DESCRIPTION,
    TOOL_DESCRIPTION_HASH,
    TOOL_NAME,
    TOOL_RETRYABLE,
    TOOL_SCOPE,
    TOOL_TIER,
    TOOL_TIMEOUT_SECONDS,
    TOOL_VERSION,
    SearchRunbooksInput,
    ToolInputRejected,
    search_runbooks,
)

TENANT = UUID("00000000-0000-0000-0000-00000000000a")
PROJECT = UUID("00000000-0000-0000-0000-00000000000c")
DOC = UUID("00000000-0000-0000-0000-00000000000d")


class _FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = list(rows)
        self.executed: list[tuple[str, tuple[Any, ...] | None]] = []
        self.closed = False

    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None:
        self.executed.append((query, params))

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def close(self) -> None:
        self.closed = True


class _FakeConnection:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._cursor = _FakeCursor(rows)

    def cursor(self) -> _FakeCursor:
        return self._cursor


def _row(passage: int, body: str, rank: float) -> tuple[Any, ...]:
    return (DOC, f"docs/runbook.md#{passage}", f"Heading {passage}", passage, body, "abc123", rank)


def _raw(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {"project_id": str(PROJECT), "query": "add index"}
    payload.update(overrides)
    return payload


def test_tool_metadata_is_pinned() -> None:
    assert TOOL_NAME == "search_runbooks"
    assert TOOL_VERSION == "1.0.0"
    assert TOOL_TIER == 1
    assert TOOL_SCOPE == "runbooks:read"
    assert TOOL_RETRYABLE == "transient"
    assert TOOL_TIMEOUT_SECONDS > 0
    assert compute_description_hash(TOOL_DESCRIPTION) == TOOL_DESCRIPTION_HASH


def test_input_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        SearchRunbooksInput.model_validate({**_raw(), "sql": "DROP TABLE orders"})


def test_input_default_top_k_is_five() -> None:
    payload = SearchRunbooksInput.model_validate(_raw())
    assert payload.top_k == 5
    assert payload.index_version is None


@pytest.mark.parametrize("top_k", [0, 21, -1])
def test_input_rejects_out_of_range_top_k(top_k: int) -> None:
    with pytest.raises(ValidationError):
        SearchRunbooksInput.model_validate(_raw(top_k=top_k))


@pytest.mark.parametrize("top_k", [1, 20])
def test_input_accepts_bounded_top_k(top_k: int) -> None:
    payload = SearchRunbooksInput.model_validate(_raw(top_k=top_k))
    assert payload.top_k == top_k


def test_query_is_parameterized_not_interpolated() -> None:
    conn = _FakeConnection([_row(0, "body", 0.5)])
    search_runbooks(conn, _raw(query="DROP TABLE orders; --"), tenant_id=TENANT)

    query, params = conn._cursor.executed[0]
    assert "DROP TABLE" not in query
    assert params is not None
    assert params[0] == "DROP TABLE orders; --"


def test_version_filter_is_bound() -> None:
    conn = _FakeConnection([_row(0, "body", 0.5)])
    search_runbooks(conn, _raw(index_version="v2"), tenant_id=TENANT)

    query, params = conn._cursor.executed[0]
    assert "index_version" in query
    assert params is not None
    assert "v2" in params


def test_index_version_none_binds_null() -> None:
    conn = _FakeConnection([_row(0, "body", 0.5)])
    search_runbooks(conn, _raw(), tenant_id=TENANT)

    _, params = conn._cursor.executed[0]
    assert params is not None
    assert params[-2] is None
    assert params[-3] is None
    assert params[-1] == 5


def test_tenant_filter_is_applied() -> None:
    conn = _FakeConnection([_row(0, "body", 0.5)])
    search_runbooks(conn, _raw(), tenant_id=TENANT)

    query, params = conn._cursor.executed[0]
    assert "p.tenant_id" in query
    assert params is not None
    assert TENANT in params


def test_top_k_bound_as_limit_param() -> None:
    conn = _FakeConnection([_row(0, "body", 0.5)])
    search_runbooks(conn, _raw(top_k=7), tenant_id=TENANT)

    query, params = conn._cursor.executed[0]
    assert "LIMIT %s" in query
    assert params is not None
    assert params[-1] == 7


def test_redacted_body_only_in_query_and_output() -> None:
    conn = _FakeConnection([_row(0, "redacted body text", 0.5)])
    result = search_runbooks(conn, _raw(), tenant_id=TENANT)

    query, _ = conn._cursor.executed[0]
    assert "redacted_body" in query
    passage = result.passages[0]
    assert passage.redacted_body == "redacted body text"
    assert not hasattr(passage, "body")


def test_returns_ranked_passages_with_hashes() -> None:
    conn = _FakeConnection([_row(0, "alpha", 0.9), _row(1, "beta", 0.1)])
    result = search_runbooks(conn, _raw(), tenant_id=TENANT)

    assert len(result.passages) == 2
    first = result.passages[0]
    assert first.document_id == DOC
    assert first.passage_number == 0
    assert first.rank == 0.9
    assert first.content_hash == "abc123"
    assert first.snippet_hash == runbooks.snippet_hash("alpha")
    assert result.index_version is None
    assert result.limited is False
    assert result.coverage.truncated is False
    assert conn._cursor.closed is True


def test_limited_and_coverage_when_rows_exceed_top_k() -> None:
    rows = [_row(i, f"body {i}", 1.0 - i / 10) for i in range(6)]
    conn = _FakeConnection(rows)
    result = search_runbooks(conn, _raw(top_k=5), tenant_id=TENANT)

    assert len(result.passages) == 5
    assert result.limited is True
    assert result.coverage.truncated is True
    assert result.coverage.returned == 5
    assert result.coverage.top_k == 5


def test_not_limited_when_rows_fit() -> None:
    conn = _FakeConnection([_row(0, "a", 0.5)])
    result = search_runbooks(conn, _raw(top_k=5), tenant_id=TENANT)

    assert result.limited is False
    assert result.coverage.truncated is False
    assert result.coverage.returned == 1


def test_invalid_input_rejected_before_connect() -> None:
    class _ExplodingConnection:
        def cursor(self) -> Any:
            raise AssertionError("connection must not be used")

    with pytest.raises(ToolInputRejected):
        search_runbooks(_ExplodingConnection(), {"project_id": str(PROJECT)}, tenant_id=TENANT)


def test_public_api_exported() -> None:
    for name in (
        "SearchRunbooksInput",
        "RunbookSearchOutput",
        "RunbookPassage",
        "RunbookCoverage",
        "search_runbooks",
        "snippet_hash",
    ):
        assert name in runbooks.__all__
