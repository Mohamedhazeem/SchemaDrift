"""Approval decision route (FR-035/036, T071).

``POST /approvals/{id}/decision`` records an authenticated approver's decision on a
pending Tier-2/Tier-3 approval. The actor and tenant come from the verified auth
context, never the client. A requester may not decide their own approval; unknown or
cross-tenant approval ids return the shared non-enumerating 404. The decision is
persisted to the tenant-scoped store; the graph resume (which performs the external
write) is driven separately from the durable checkpoint.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from schemadrift.agent.approvals import (
    ApprovalAccessDenied,
    ApprovalStore,
    RequesterCannotDecide,
    decide,
)
from schemadrift.api.deps import AuthContext, get_approval_store, require_auth
from schemadrift.api.errors import ErrorCode, authorization_denied, cross_tenant, error
from schemadrift_core.domain.approval import ApprovalDecision

router = APIRouter(prefix="/approvals", dependencies=[Depends(require_auth)])


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ApprovalDecision


@router.post("/{approval_id}/decision", response_model=None)
async def decide_approval(
    approval_id: UUID,
    body: DecisionRequest,
    auth: Annotated[AuthContext, Depends(require_auth)],
    store: Annotated[ApprovalStore, Depends(get_approval_store)],
) -> dict[str, Any]:
    try:
        updated = decide(
            store=store,
            tenant_id=auth.tenant_id,
            approval_id=approval_id,
            actor_id=auth.actor_id,
            decision=body.decision,
        )
    except ApprovalAccessDenied:
        raise cross_tenant() from None
    except RequesterCannotDecide:
        raise authorization_denied() from None
    except ValueError:
        raise error(ErrorCode.VALIDATION_ERROR) from None
    return {
        "approval_id": str(updated.id),
        "decision": updated.decision.value,
        "execution_status": updated.execution_status.value,
    }
