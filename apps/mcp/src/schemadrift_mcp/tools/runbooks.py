from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from schemadrift_mcp.registry.manifest import compute_description_hash

TOOL_NAME = "search_runbooks"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = "Full-text/BM25 retrieval of versioned, redacted runbook passages for a project."
TOOL_TIER = 1
TOOL_SCOPE = "runbooks:read"
TOOL_TIMEOUT_SECONDS = 30.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "transient"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)

_MAX_TOP_K = 20

_RUNBOOK_SEARCH_QUERY = (
    "WITH q AS ("
    "SELECT plainto_tsquery('english', %s) AS q"
    ") "
    "SELECT p.document_id, d.path, p.heading, p.passage_number, p.redacted_body, "
    "encode(p.content_hash, 'hex') AS content_hash, "
    "ts_rank_cd(p.search_vector, q.q) AS rank "
    "FROM app.runbook_passages p "
    "JOIN app.runbook_documents d ON d.tenant_id = p.tenant_id AND d.id = p.document_id "
    "CROSS JOIN q "
    "WHERE p.search_vector @@ q.q "
    "AND p.tenant_id = %s "
    "AND d.project_id = %s "
    "AND (d.index_version = %s OR %s IS NULL) "
    "ORDER BY rank DESC "
    "LIMIT %s"
)

_COLUMNS = (
    "document_id",
    "path",
    "heading",
    "passage_number",
    "redacted_body",
    "content_hash",
    "rank",
)


class RunbookSearchError(RuntimeError):
    pass


class ToolInputRejected(RunbookSearchError):
    pass


class SearchRunbooksInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    project_id: UUID
    query: str
    top_k: int = Field(5, ge=1, le=_MAX_TOP_K)
    index_version: str | None = None


class RunbookPassage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document_id: UUID
    path: str
    heading: str | None
    passage_number: int
    redacted_body: str
    snippet_hash: str
    content_hash: str
    rank: float


class RunbookCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index_version: str | None
    top_k: int
    returned: int
    truncated: bool


class RunbookSearchOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passages: tuple[RunbookPassage, ...]
    index_version: str | None
    limited: bool
    coverage: RunbookCoverage


class _Cursor(Protocol):
    def execute(self, query: str, params: tuple[Any, ...] | None = None) -> None: ...

    def fetchall(self) -> list[tuple[Any, ...]]: ...

    def close(self) -> None: ...


class Connection(Protocol):
    def cursor(self) -> _Cursor: ...


def snippet_hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _to_passage(row: tuple[Any, ...]) -> RunbookPassage:
    record = dict(zip(_COLUMNS, row, strict=False))
    body = str(record["redacted_body"])
    return RunbookPassage(
        document_id=record["document_id"],
        path=str(record["path"]),
        heading=None if record["heading"] is None else str(record["heading"]),
        passage_number=int(record["passage_number"]),
        redacted_body=body,
        snippet_hash=snippet_hash(body),
        content_hash=str(record["content_hash"]),
        rank=float(record["rank"]),
    )


def search_runbooks(
    conn: Connection, raw: Mapping[str, object], *, tenant_id: UUID
) -> RunbookSearchOutput:
    try:
        payload = SearchRunbooksInput.model_validate(raw)
    except ValidationError as exc:
        raise ToolInputRejected(str(exc)) from exc

    params = (
        payload.query,
        tenant_id,
        payload.project_id,
        payload.index_version,
        payload.index_version,
        payload.top_k,
    )
    cursor = conn.cursor()
    try:
        cursor.execute(_RUNBOOK_SEARCH_QUERY, params)
        rows = list(cursor.fetchall())
    finally:
        cursor.close()

    truncated = len(rows) > payload.top_k
    passages = tuple(_to_passage(row) for row in rows[: payload.top_k])
    coverage = RunbookCoverage(
        index_version=payload.index_version,
        top_k=payload.top_k,
        returned=len(passages),
        truncated=truncated,
    )
    return RunbookSearchOutput(
        passages=passages,
        index_version=payload.index_version,
        limited=truncated,
        coverage=coverage,
    )


__all__ = [
    "TOOL_DESCRIPTION",
    "TOOL_DESCRIPTION_HASH",
    "TOOL_NAME",
    "TOOL_OUTPUT_CAP_BYTES",
    "TOOL_RETRYABLE",
    "TOOL_SCOPE",
    "TOOL_TIER",
    "TOOL_TIMEOUT_SECONDS",
    "TOOL_VERSION",
    "Connection",
    "RunbookCoverage",
    "RunbookPassage",
    "RunbookSearchError",
    "RunbookSearchOutput",
    "SearchRunbooksInput",
    "ToolInputRejected",
    "search_runbooks",
    "snippet_hash",
]
