"""Tier-2 sandbox approval gate (FR-028/035, US5-AS1, T108/T106).

Creating or applying a candidate in the disposable sandbox is a Tier-2 action.
The flow persists a canonical approval payload (approver, payload hash, resource
budget, 24h expiry) and returns ``awaiting_approval`` *before* any sandbox is
provisioned; no runner is invoked until an approved, unexpired, hash-matching
approval exists. On resume it revalidates the exact action hash, honours expiry,
re-authorizes the write (actor role, tenant, installation, repository permission,
target branch, action hash — T106), and only then invokes the injected
:class:`SandboxRunner`. The runner is a port: the real per-run Docker backend is
an infrastructure adapter and is never called here.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypedDict, runtime_checkable
from uuid import NAMESPACE_URL, UUID, uuid5

from schemadrift.agent.approvals import ApprovalAccessDenied, ApprovalStore, ExternalWriteAuthorizer
from schemadrift.application.notifications import (
    NotificationRequest,
    Notifier,
    default_destinations,
)
from schemadrift_core.domain.approval import (
    Approval,
    ApprovalActionType,
    ApprovalDecision,
    ApprovalPayloadMismatch,
    ApprovalTier,
    ExecutionStatus,
    compute_action_hash,
    is_expired,
    verify_action_hash,
)

__all__ = [
    "SandboxFlowState",
    "SandboxResult",
    "SandboxRunner",
    "approval_view",
    "create_sandbox_approval",
    "resume_sandbox",
]

_APPROVAL_TTL = timedelta(hours=24)
_SANDBOX_NAMESPACE = uuid5(NAMESPACE_URL, "schemadrift:sandbox-approval")


class SandboxFlowState(TypedDict, total=False):
    tenant_id: UUID
    analysis_id: UUID
    proposal_id: UUID | None
    requested_by: UUID
    action_type: str
    fixture_id: str
    postgres_image_digest: str
    resource_limits: Mapping[str, Any]
    expected_cost_micro_usd: int
    installation_id: str
    owner: str
    repo: str
    base_branch: str
    approval_id: UUID
    approval_status: str
    sandbox_status: str
    sandbox_result: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class SandboxResult:
    status: str
    plan: Mapping[str, Any] | None = None
    environment_fingerprint: Mapping[str, Any] | None = None


@runtime_checkable
class SandboxRunner(Protocol):
    def run(
        self,
        *,
        tenant_id: UUID,
        analysis_id: UUID,
        proposal_id: UUID | None,
        fixture_id: str,
        postgres_image_digest: str,
        resource_limits: Mapping[str, Any],
        action_type: str,
    ) -> SandboxResult: ...


def _approval_id(tenant_id: UUID, analysis_id: UUID, action_type: str) -> UUID:
    return uuid5(_SANDBOX_NAMESPACE, f"{tenant_id}:{analysis_id}:{action_type}")


def _payload(state: SandboxFlowState) -> dict[str, Any]:
    return {
        "action_type": state["action_type"],
        "fixture_id": state["fixture_id"],
        "postgres_image_digest": state["postgres_image_digest"],
        "resource_limits": dict(state["resource_limits"]),
        "expected_cost_micro_usd": int(state.get("expected_cost_micro_usd", 0)),
    }


def _idempotency_key(tenant_id: UUID, analysis_id: UUID, action_hash: bytes) -> str:
    return f"sandbox:{tenant_id}:{analysis_id}:{action_hash.hex()}"


def approval_view(approval: Approval) -> dict[str, Any]:
    """Render the approval-screen data (image/digest, data source, caps, cost)."""
    payload = dict(approval.action_payload)
    return {
        "approval_id": str(approval.id),
        "analysis_id": str(approval.analysis_id),
        "action_type": approval.action_type.value,
        "tier": int(approval.tier),
        "decision": approval.decision.value,
        "execution_status": approval.execution_status.value,
        "requested_at": approval.requested_at.isoformat(),
        "expires_at": approval.expires_at.isoformat(),
        "action_hash": approval.action_hash.hex(),
        "fixture_id": payload.get("fixture_id"),
        "postgres_image_digest": payload.get("postgres_image_digest"),
        "resource_limits": payload.get("resource_limits"),
        "expected_cost_micro_usd": payload.get("expected_cost_micro_usd", 0),
    }


async def create_sandbox_approval(
    state: SandboxFlowState, approvals: ApprovalStore, notifier: Notifier
) -> Approval:
    """Persist the Tier-2 approval and notify; never runs the sandbox (FR-028/035)."""
    tenant_id = state["tenant_id"]
    analysis_id = state["analysis_id"]
    action_type = state["action_type"]
    payload = _payload(state)
    action_hash = compute_action_hash(payload)
    approval_id = _approval_id(tenant_id, analysis_id, action_type)
    now = datetime.now(UTC)
    approval = approvals.get(tenant_id, approval_id)
    if approval is None:
        approval = Approval(
            tenant_id=tenant_id,
            id=approval_id,
            analysis_id=analysis_id,
            proposal_id=state.get("proposal_id"),
            action_type=ApprovalActionType(action_type),
            tier=ApprovalTier.TWO,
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
                subject=f"Approval required: sandbox {action_type}",
                body=f"Analysis {analysis_id} requests a Tier-2 sandbox action ({action_type}).",
            ),
            default_destinations(os.environ),
        )
    return approval


def _tier2_claimable(approval: Approval, now: datetime) -> bool:
    return (
        approval.decision == ApprovalDecision.APPROVED
        and not is_expired(approval, now)
        and approval.execution_status == ExecutionStatus.NOT_STARTED
        and approval.tier == ApprovalTier.TWO
    )


def resume_sandbox(
    state: SandboxFlowState,
    approvals: ApprovalStore,
    runner: SandboxRunner,
    authorizer: ExternalWriteAuthorizer | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run the sandbox only for an approved, unexpired, hash-matching approval."""
    tenant_id = state["tenant_id"]
    approval_id = state.get("approval_id")
    if approval_id is None:
        return {"approval_status": ApprovalDecision.PENDING.value}
    approval = approvals.get(tenant_id, approval_id)
    if approval is None or approval.tenant_id != tenant_id:
        return {"approval_status": ApprovalDecision.PENDING.value}
    moment = now or datetime.now(UTC)
    try:
        verify_action_hash(approval)
    except ApprovalPayloadMismatch:
        return {"approval_status": ApprovalDecision.INVALIDATED.value}
    if is_expired(approval, moment):
        return {"approval_status": ApprovalDecision.EXPIRED.value}
    if not _tier2_claimable(approval, moment):
        return {"approval_status": approval.decision.value}
    payload = dict(approval.action_payload)
    if authorizer is not None:
        try:
            authorizer.authorize(
                tenant_id=tenant_id,
                actor_id=approval.decided_by or approval.requested_by,
                installation_id=state.get("installation_id", ""),
                owner=state.get("owner", ""),
                repo=payload.get("repo", ""),
                base_branch=payload.get("base_branch", ""),
                action_hash=approval.action_hash,
            )
        except ApprovalAccessDenied:
            return {"approval_status": approval.decision.value, "reauthorized": False}
    result = runner.run(
        tenant_id=tenant_id,
        analysis_id=approval.analysis_id,
        proposal_id=approval.proposal_id,
        fixture_id=str(payload["fixture_id"]),
        postgres_image_digest=str(payload["postgres_image_digest"]),
        resource_limits=dict(payload["resource_limits"]),
        action_type=approval.action_type.value,
    )
    return {
        "approval_status": ExecutionStatus.SUCCEEDED.value,
        "sandbox_status": result.status,
        "sandbox_result": {
            "status": result.status,
            "plan": dict(result.plan) if result.plan is not None else None,
            "environment_fingerprint": dict(result.environment_fingerprint)
            if result.environment_fingerprint is not None
            else None,
        },
    }
