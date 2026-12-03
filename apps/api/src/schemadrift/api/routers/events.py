"""Server-sent progress stream for an analysis (FR-026, US7-AS2, T034).

The stream is authorized before any frame is produced: the analysis must belong
to the verified tenant or the shared non-enumerating 404 is returned and no
event channel is opened. The ``thread_id`` is the tenant-scoped checkpoint
identity, so a tenant can never subscribe to another tenant's progress.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse

from schemadrift.agent.checkpointer import build_thread_id
from schemadrift.api.deps import AuthContext, get_analysis_repo, require_auth
from schemadrift.api.errors import cross_tenant
from schemadrift_core.application.ports.repositories import AnalysisRunRepository

router = APIRouter(prefix="/analyses", dependencies=[Depends(require_auth)])

_TERMINAL = frozenset({"complete", "partial", "failed", "cancelled"})


def _frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _stream(status: str, thread_id: str, analysis_id: UUID) -> AsyncIterator[str]:
    yield _frame("progress", {"status": status, "thread_id": thread_id})
    terminal: dict[str, Any] = {"status": status, "thread_id": thread_id}
    if status not in _TERMINAL:
        terminal["resume_url"] = f"/analyses/{analysis_id}/resume"
    yield _frame("terminal", terminal)


@router.get("/{analysis_id}/events", response_model=None)
async def stream_events(
    analysis_id: UUID,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
) -> StreamingResponse | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        exc: HTTPException = cross_tenant()
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    thread_id = build_thread_id(auth.tenant_id, analysis_id)
    return StreamingResponse(
        _stream(run.status.value, thread_id, analysis_id), media_type="text/event-stream"
    )
