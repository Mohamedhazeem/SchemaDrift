from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypedDict, runtime_checkable
from uuid import NAMESPACE_URL, UUID, uuid5

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from schemadrift.agent.checkpointer import TenantAwareCheckpointer
from schemadrift.application.notifications import (
    NotificationRequest,
    Notifier,
    default_destinations,
)
from schemadrift_core.application.ports.github import DraftPullRequest, GitHubDraftPublisher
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


class AmbiguousExternalOutcome(RuntimeError):
    """Raised by a publisher when an external write may have happened but is unconfirmed.

    Per FR-038 the approval must transition to ``UNCERTAIN`` and be reconciled
    before any retry; it must never silently return to ``NOT_STARTED``.
    """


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

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[Approval]: ...


@runtime_checkable
class Reconciler(Protocol):
    def reconcile(
        self, approval: Approval, *, installation_id: str, owner: str, repo: str
    ) -> DraftPullRequest | None: ...


@runtime_checkable
class ExternalWriteAuthorizer(Protocol):
    """Re-authorizes an external write immediately before it runs (FR-037, T106).

    Implementations MUST raise :class:`ApprovalAccessDenied` when the actor role,
    tenant, installation, repository permission, target branch, or action hash no
    longer authorizes the exact approved action.
    """

    def authorize(
        self,
        *,
        tenant_id: UUID,
        actor_id: UUID,
        installation_id: str,
        owner: str,
        repo: str,
        base_branch: str,
        action_hash: bytes,
    ) -> None: ...


class InMemoryApprovalStore:
    def __init__(self) -> None:
        self._items: dict[tuple[UUID, UUID], Approval] = {}

    def put(self, approval: Approval) -> None:
        self._items[(approval.tenant_id, approval.id)] = approval

    def get(self, tenant_id: UUID, approval_id: UUID) -> Approval | None:
        return self._items.get((tenant_id, approval_id))

    def list_by_analysis(self, tenant_id: UUID, analysis_id: UUID) -> Sequence[Approval]:
        return tuple(
            approval
            for (row_tenant, _), approval in self._items.items()
            if row_tenant == tenant_id and approval.analysis_id == analysis_id
        )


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


async def request_github_draft_pr(
    state: PRFlowState, approvals: ApprovalStore, notifier: Notifier
) -> dict[str, Any]:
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
            default_destinations(os.environ),
        )
    interrupt({"approval_id": str(approval.id), "action_hash": action_hash.hex()})
    return {"approval_id": approval.id, "action_hash": action_hash.hex()}


async def resume_after_approval(
    state: PRFlowState,
    config: RunnableConfig,
    approvals: ApprovalStore,
    publisher: GitHubDraftPublisher,
    checkpointer: TenantAwareCheckpointer,
    reconciler: Reconciler | None = None,
    authorizer: ExternalWriteAuthorizer | None = None,
) -> dict[str, Any]:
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
    if authorizer is not None:
        authorizer.authorize(
            tenant_id=tenant_id,
            actor_id=_fallback_actor(approval),
            installation_id=state["installation_id"],
            owner=state["owner"],
            repo=str(payload["repo"]),
            base_branch=str(payload["base_branch"]),
            action_hash=approval.action_hash,
        )
    in_progress = replace(approval, execution_status=ExecutionStatus.IN_PROGRESS)
    approvals.put(in_progress)
    try:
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
    except AmbiguousExternalOutcome:
        return await _reconcile_uncertain(state, approvals, in_progress, reconciler)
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


async def _reconcile_uncertain(
    state: PRFlowState,
    approvals: ApprovalStore,
    in_progress: Approval,
    reconciler: Reconciler | None,
) -> dict[str, Any]:
    uncertain = replace(in_progress, execution_status=ExecutionStatus.UNCERTAIN)
    approvals.put(uncertain)
    if reconciler is None:
        return {"approval_status": ExecutionStatus.UNCERTAIN.value}
    payload = in_progress.action_payload
    resolved = reconciler.reconcile(
        uncertain,
        installation_id=state["installation_id"],
        owner=state["owner"],
        repo=str(payload["repo"]),
    )
    if resolved is None:
        return {"approval_status": ExecutionStatus.UNCERTAIN.value}
    succeeded = replace(
        uncertain,
        execution_status=ExecutionStatus.SUCCEEDED,
        external_resource_id=resolved.id,
        external_resource_url=resolved.url,
    )
    approvals.put(succeeded)
    return {
        "approval_status": ExecutionStatus.SUCCEEDED.value,
        "external_resource_id": resolved.id,
        "external_resource_url": resolved.url,
    }
