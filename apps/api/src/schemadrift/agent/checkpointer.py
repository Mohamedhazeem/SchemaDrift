"""Tenant-aware LangGraph checkpoint adapter (T020).

Wraps a LangGraph PostgreSQL checkpointer and enforces tenant isolation on every
read, write, and resume. The graph ``thread_id`` is ``<tenant_uuid>:<analysis_uuid>``
(architecture.md §5.8). The wrapped saver is never called until the thread identity
has been parsed and the owning tenant has been authorized for that analysis, so a
mismatched or unknown tenant is rejected before any graph state is exposed.

This module is an adapter only: it holds no domain rules and imports no domain
policy. Tenant ownership is delegated to an injected ``AnalysisAuthorizer``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.postgres.base import BasePostgresSaver

_SEPARATOR = ":"


class CheckpointAccessDenied(RuntimeError):
    """Raised when a checkpoint operation is not authorized for the tenant/analysis."""


@runtime_checkable
class AnalysisAuthorizer(Protocol):
    """Authorizes that ``analysis_id`` belongs to ``tenant_id``.

    Implementations MUST raise ``CheckpointAccessDenied`` (or a subclass) when the
    analysis is unknown or owned by another tenant, and return ``None`` otherwise.
    """

    def authorize(self, tenant_id: UUID, analysis_id: UUID) -> None: ...


def build_thread_id(tenant_id: UUID, analysis_id: UUID) -> str:
    return f"{tenant_id}{_SEPARATOR}{analysis_id}"


def parse_thread_id(thread_id: str) -> tuple[UUID, UUID]:
    tenant_str, separator, analysis_str = thread_id.partition(_SEPARATOR)
    if not separator or not tenant_str or not analysis_str or _SEPARATOR in analysis_str:
        raise CheckpointAccessDenied("malformed checkpoint thread_id")
    try:
        return UUID(tenant_str), UUID(analysis_str)
    except ValueError:
        raise CheckpointAccessDenied("malformed checkpoint thread_id") from None


def _thread_id(config: RunnableConfig | None) -> str:
    if not isinstance(config, Mapping):
        raise CheckpointAccessDenied("missing checkpoint config")
    configurable = config.get("configurable")
    if not isinstance(configurable, Mapping):
        raise CheckpointAccessDenied("missing checkpoint thread")
    thread_id = configurable.get("thread_id")
    if not isinstance(thread_id, str) or not thread_id:
        raise CheckpointAccessDenied("missing checkpoint thread")
    return thread_id


class TenantAwareCheckpointer:
    """Authorize-and-delegate wrapper around a LangGraph PostgreSQL saver."""

    def __init__(self, inner: BasePostgresSaver, authorizer: AnalysisAuthorizer) -> None:
        self._inner = inner
        self._authorizer = authorizer

    def _authorize(self, config: RunnableConfig | None) -> tuple[UUID, UUID]:
        tenant_id, analysis_id = parse_thread_id(_thread_id(config))
        self._authorizer.authorize(tenant_id, analysis_id)
        return tenant_id, analysis_id

    def authorize_thread(self, config: RunnableConfig | None) -> tuple[UUID, UUID]:
        return self._authorize(config)

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        self._authorize(config)
        return self._inner.get_tuple(config)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        self._authorize(config)
        return self._inner.list(config, filter=filter, before=before, limit=limit)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        self._authorize(config)
        return self._inner.put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self._authorize(config)
        self._inner.put_writes(config, writes, task_id, task_path)

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        self._authorize(config)
        return await self._inner.aget_tuple(config)

    def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        self._authorize(config)
        return self._aiter(config, filter=filter, before=before, limit=limit)

    async def _aiter(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        async for item in self._inner.alist(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        self._authorize(config)
        return await self._inner.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self._authorize(config)
        await self._inner.aput_writes(config, writes, task_id, task_path)


__all__ = [
    "AnalysisAuthorizer",
    "CheckpointAccessDenied",
    "TenantAwareCheckpointer",
    "build_thread_id",
    "parse_thread_id",
]
