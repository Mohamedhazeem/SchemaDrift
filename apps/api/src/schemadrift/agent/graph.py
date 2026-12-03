"""Tier-3 GitHub draft pull-request graph (FR-036/037/038/046, SC-006/007, T072/T076).

Wires the only first-release external write behind a durable approval gate. The
``request_github_draft_pr`` node persists a canonical action payload and raises
``interrupt`` *before* any external call. The ``resume_after_approval`` node
re-authorizes the thread, reloads the approval, revalidates the exact action hash,
honours expiry, and only then creates the draft pull request idempotently. The
graph performs no network I/O itself: the publisher is an injected port and the
real GitHub HTTP adapter is escalated per constitution section 9.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypedDict, runtime_checkable
from uuid import NAMESPACE_URL, UUID, uuid5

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
from langgraph.types import interrupt

from schemadrift.agent.checkpointer import TenantAwareCheckpointer
from schemadrift.application.notifications import NotificationRequest, Notifier
from schemadrift_core.application.ports.github import GitHubDraftPublisher
from schemadrift_core.domain.approval import (
    Approval,
    ApprovalActionType,
    ApprovalDecision,
    ApprovalPayloadMismatch,
    ApprovalTier,
    ExecutionStatus,
    compute_action_hash,
    is_claimable,
    is_expired,
    transition,
    verify_action_hash,
)

_APPROVAL_TTL = timedelta(hours=24)
_APPROVAL_NAMESPACE = uuid5(NAMESPACE_URL, "schemadrift:approval")
_ACTION_TYPE_SLUG = ApprovalActionType.GITHUB_DRAFT_PR.value


class ApprovalAccessDenied(RuntimeError):
    """Raised when an approval is unknown or owned by another tenant."""


class RequesterCannotDecide(ValueError):
    """Raised when the requester tries to decide their own approval."""


class PRFlowState(TypedDict, total=False):
    tenant_id: UUID
    analysis_id: UUID
    installation_id: str
    owner: str
    repo: str
    base_branch: str
    branch_name: str
    title: str
    body: str
    migration_sql: bytes
    report: Mapping[str, Any]
    requested_by: UUID
    proposal_id: UUID | None
    approval_id: UUID
    approval_status: str
    external_resource_id: str
    external_resource_url: str


@runtime_checkable
class ApprovalStore(Protocol):
    def put(self, approval: Approval) -> None: ...

    def get(self, tenant_id: UUID, approval_id: UUID) -> Approval | None: ...


class InMemoryApprovalStore:
    def __init__(self) -> None:
        self._items: dict[tuple[UUID, UUID], Approval] = {}

    def put(self, approval: Approval) -> None:
        self._items[(approval.tenant_id, approval.id)] = approval

    def get(self, tenant_id: UUID, approval_id: UUID) -> Approval | None:
        return self._items.get((tenant_id, approval_id))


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


def _report_digest(report: Mapping[str, Any]) -> str:
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _action_payload(state: PRFlowState) -> dict[str, Any]:
    return {
        "repo": state["repo"],
        "base_branch": state["base_branch"],
        "branch_name": state["branch_name"],
        "title": state["title"],
        "body": state["body"],
        "migration_sql_sha256": hashlib.sha256(state["migration_sql"]).hexdigest(),
        "report_sha256": _report_digest(state.get("report") or {}),
    }


def _approval_id(tenant_id: UUID, analysis_id: UUID) -> UUID:
    return uuid5(_APPROVAL_NAMESPACE, f"{tenant_id}:{analysis_id}:{_ACTION_TYPE_SLUG}")


def _idempotency_key(tenant_id: UUID, analysis_id: UUID, action_hash: bytes) -> str:
    return f"github-draft-pr:{tenant_id}:{analysis_id}:{action_hash.hex()}"


def _fallback_actor(approval: Approval) -> UUID:
    return approval.decided_by if approval.decided_by is not None else approval.requested_by


def decide(
    *,
    store: ApprovalStore,
    tenant_id: UUID,
    approval_id: UUID,
    actor_id: UUID,
    decision: ApprovalDecision,
    now: datetime | None = None,
) -> Approval:
    approval = store.get(tenant_id, approval_id)
    if approval is None or approval.tenant_id != tenant_id:
        raise ApprovalAccessDenied("unknown approval")
    if actor_id == approval.requested_by:
        raise RequesterCannotDecide("requester cannot decide their own approval")
    moment = now if now is not None else datetime.now(UTC)
    updated = transition(approval, decision, actor_id=actor_id, now=moment)
    store.put(updated)
    return updated


def build_graph(
    *,
    checkpointer: TenantAwareCheckpointer,
    publisher: GitHubDraftPublisher,
    notifier: Notifier,
    store: ApprovalStore | None = None,
) -> CompiledStateGraph[PRFlowState, Any, Any, Any]:
    approvals = store if store is not None else InMemoryApprovalStore()

    async def request_github_draft_pr(state: PRFlowState) -> dict[str, Any]:
        tenant_id = state["tenant_id"]
        analysis_id = state["analysis_id"]
        payload = _action_payload(state)
        action_hash = compute_action_hash(payload)
        approval_id = _approval_id(tenant_id, analysis_id)
        now = datetime.now(UTC)
        approval = approvals.get(tenant_id, approval_id)
        if approval is None:
            approval = Approval(
                tenant_id=tenant_id,
                id=approval_id,
                analysis_id=analysis_id,
                proposal_id=state.get("proposal_id"),
                action_type=ApprovalActionType.GITHUB_DRAFT_PR,
                tier=ApprovalTier.THREE,
                action_payload=payload,
                action_hash=action_hash,
                requested_by=state["requested_by"],
                decided_by=None,
                decision=ApprovalDecision.PENDING,
                requested_at=now,
                decided_at=None,
                expires_at=now + _APPROVAL_TTL,
                idempotency_key=_idempotency_key(tenant_id, analysis_id, action_hash),
                execution_status=ExecutionStatus.NOT_STARTED,
                external_resource_id=None,
                external_resource_url=None,
            )
            approvals.put(approval)
            await notifier.notify(
                NotificationRequest(
                    tenant_id=tenant_id,
                    actor_id=state["requested_by"],
                    approval_id=approval_id,
                    subject=f"Approval required: draft pull request for {analysis_id}",
                    body=f"Analysis {analysis_id} requests a GitHub draft pull request.",
                ),
                (),
            )
        interrupt({"approval_id": str(approval.id), "action_hash": action_hash.hex()})
        return {"approval_id": approval.id, "action_hash": action_hash.hex()}

    async def resume_after_approval(state: PRFlowState, config: RunnableConfig) -> dict[str, Any]:
        tenant_id, _analysis_id = checkpointer.authorize_thread(config)
        approval_id = state.get("approval_id")
        if approval_id is None:
            raise ApprovalAccessDenied("missing approval reference")
        approval = approvals.get(tenant_id, approval_id)
        if approval is None or approval.tenant_id != tenant_id:
            raise ApprovalAccessDenied("unknown approval")
        now = datetime.now(UTC)
        try:
            verify_action_hash(approval)
        except ApprovalPayloadMismatch:
            invalidated = transition(
                approval,
                ApprovalDecision.INVALIDATED,
                actor_id=_fallback_actor(approval),
                now=now,
                reason_code="payload_mismatch",
            )
            approvals.put(invalidated)
            return {"approval_status": ApprovalDecision.INVALIDATED.value}
        if is_expired(approval, now):
            expired = transition(
                approval,
                ApprovalDecision.EXPIRED,
                actor_id=_fallback_actor(approval),
                now=now,
                reason_code="expired",
            )
            approvals.put(expired)
            return {"approval_status": ApprovalDecision.EXPIRED.value}
        if not is_claimable(approval, now):
            return {"approval_status": approval.decision.value}
        payload = approval.action_payload
        pull_request = await publisher.create_draft_pull_request(
            installation_id=state["installation_id"],
            owner=state["owner"],
            repo=str(payload["repo"]),
            base_branch=str(payload["base_branch"]),
            head_branch=str(payload["branch_name"]),
            title=str(payload["title"]),
            body=str(payload["body"]),
            idempotency_key=approval.idempotency_key,
        )
        in_progress = replace(approval, execution_status=ExecutionStatus.IN_PROGRESS)
        approvals.put(in_progress)
        succeeded = replace(
            in_progress,
            execution_status=ExecutionStatus.SUCCEEDED,
            external_resource_id=pull_request.id,
            external_resource_url=pull_request.url,
        )
        approvals.put(succeeded)
        return {
            "approval_status": ExecutionStatus.SUCCEEDED.value,
            "external_resource_id": pull_request.id,
            "external_resource_url": pull_request.url,
        }

    builder: StateGraph[PRFlowState, Any, Any, Any] = StateGraph(PRFlowState)
    builder.add_node("request_github_draft_pr", request_github_draft_pr)
    builder.add_node("resume_after_approval", resume_after_approval)
    builder.add_edge(START, "request_github_draft_pr")
    builder.add_edge("request_github_draft_pr", "resume_after_approval")
    builder.add_edge("resume_after_approval", END)
    return builder.compile(checkpointer=_TenantAwareGraphSaver(checkpointer))


__all__ = [
    "ApprovalAccessDenied",
    "ApprovalStore",
    "InMemoryApprovalStore",
    "PRFlowState",
    "RequesterCannotDecide",
    "build_graph",
    "decide",
]
