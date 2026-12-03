from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from schemadrift.agent.approvals import (
    ApprovalStore,
    ExternalWriteAuthorizer,
    InMemoryApprovalStore,
    PRFlowState,
    Reconciler,
    request_github_draft_pr,
    resume_after_approval,
)
from schemadrift.agent.checkpointer import TenantAwareCheckpointer
from schemadrift.application.notifications import Notifier
from schemadrift_core.application.ports.github import GitHubDraftPublisher


class _TenantAwareGraphSaver(BaseCheckpointSaver[str]):
    def __init__(self, delegate: TenantAwareCheckpointer) -> None:
        self._delegate = delegate

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self._delegate.get_tuple(config)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self._delegate.put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self._delegate.put_writes(config, writes, task_id, task_path)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        return self._delegate.list(config, filter=filter, before=before, limit=limit)

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await self._delegate.aget_tuple(config)

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await self._delegate.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await self._delegate.aput_writes(config, writes, task_id, task_path)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        async for item in self._delegate.alist(config, filter=filter, before=before, limit=limit):
            yield item


def build_graph(
    *,
    checkpointer: TenantAwareCheckpointer,
    publisher: GitHubDraftPublisher,
    notifier: Notifier,
    store: ApprovalStore | None = None,
    reconciler: Reconciler | None = None,
    authorizer: ExternalWriteAuthorizer | None = None,
) -> CompiledStateGraph[PRFlowState, Any, Any, Any]:
    approvals = store if store is not None else InMemoryApprovalStore()

    async def request_node(state: PRFlowState) -> dict[str, Any]:
        return await request_github_draft_pr(state, approvals, notifier)

    async def resume_node(state: PRFlowState, config: RunnableConfig) -> dict[str, Any]:
        return await resume_after_approval(
            state, config, approvals, publisher, checkpointer, reconciler, authorizer
        )

    builder: StateGraph[PRFlowState, Any, Any, Any] = StateGraph(PRFlowState)
    builder.add_node("request_github_draft_pr", request_node)
    builder.add_node("resume_after_approval", resume_node)
    builder.add_edge(START, "request_github_draft_pr")
    builder.add_edge("request_github_draft_pr", "resume_after_approval")
    builder.add_edge("resume_after_approval", END)
    return builder.compile(checkpointer=_TenantAwareGraphSaver(checkpointer))
