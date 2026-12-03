from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import IntEnum, StrEnum
from typing import Any
from uuid import UUID

_ZERO = timedelta(0)


class ApprovalActionType(StrEnum):
    SANDBOX_CREATE = "sandbox_create"
    SANDBOX_APPLY = "sandbox_apply"
    SAVE_PROPOSAL = "save_proposal"
    GITHUB_DRAFT_PR = "github_draft_pr"


class ApprovalTier(IntEnum):
    TWO = 2
    THREE = 3


class ApprovalDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"


class ExecutionStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    SUCCEEDED = "succeeded"
    UNCERTAIN = "uncertain"
    FAILED = "failed"


class InvalidApprovalTransition(ValueError):
    pass


class ApprovalExpired(ValueError):
    pass


class ApprovalPayloadMismatch(ValueError):
    pass


def _require_utc(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) != _ZERO:
        raise ValueError(f"{field} must be timezone-aware UTC")


@dataclass(frozen=True, slots=True)
class Approval:
    tenant_id: UUID
    id: UUID
    analysis_id: UUID
    proposal_id: UUID | None
    action_type: ApprovalActionType
    tier: ApprovalTier
    action_payload: Mapping[str, Any]
    action_hash: bytes
    requested_by: UUID
    decided_by: UUID | None
    decision: ApprovalDecision
    requested_at: datetime
    decided_at: datetime | None
    expires_at: datetime
    idempotency_key: str
    execution_status: ExecutionStatus
    external_resource_id: str | None
    external_resource_url: str | None

    def __post_init__(self) -> None:
        _require_utc(self.requested_at, "requested_at")
        _require_utc(self.expires_at, "expires_at")
        if self.decided_at is not None:
            _require_utc(self.decided_at, "decided_at")
        if not self.action_hash:
            raise ValueError("action_hash must be non-empty")
        if not self.idempotency_key:
            raise ValueError("idempotency_key must be non-empty")
        if self.tier not in (ApprovalTier.TWO, ApprovalTier.THREE):
            raise ValueError(f"tier must be 2 or 3, got {self.tier!r}")
        if self.expires_at <= self.requested_at:
            raise ValueError("expires_at must be after requested_at")


@dataclass(frozen=True, slots=True)
class ApprovalHistoryEntry:
    tenant_id: UUID
    approval_id: UUID
    actor_id: UUID
    from_status: str
    to_status: str
    reason_code: str | None
    occurred_at: datetime
    action_hash: bytes

    def __post_init__(self) -> None:
        _require_utc(self.occurred_at, "occurred_at")
        if not self.action_hash:
            raise ValueError("action_hash must be non-empty")


_ALLOWED_TRANSITIONS: Mapping[ApprovalDecision, frozenset[ApprovalDecision]] = {
    ApprovalDecision.PENDING: frozenset(
        {
            ApprovalDecision.APPROVED,
            ApprovalDecision.REJECTED,
            ApprovalDecision.EXPIRED,
            ApprovalDecision.INVALIDATED,
        }
    ),
    ApprovalDecision.APPROVED: frozenset({ApprovalDecision.INVALIDATED}),
    ApprovalDecision.REJECTED: frozenset(),
    ApprovalDecision.EXPIRED: frozenset(),
    ApprovalDecision.INVALIDATED: frozenset(),
}


def compute_action_hash(payload: Mapping[str, Any]) -> bytes:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).digest()


def is_expired(approval: Approval, now: datetime) -> bool:
    return approval.expires_at <= now


def can_transition(current: ApprovalDecision, target: ApprovalDecision) -> bool:
    allowed = _ALLOWED_TRANSITIONS.get(current)
    if allowed is None:
        return False
    return target in allowed


def transition(
    approval: Approval,
    target: ApprovalDecision,
    *,
    actor_id: UUID,
    now: datetime,
    reason_code: str | None = None,
) -> Approval:
    _require_utc(now, "now")
    if not can_transition(approval.decision, target):
        raise InvalidApprovalTransition(
            f"cannot transition from {approval.decision.value} to {target.value}"
        )
    if target is not ApprovalDecision.EXPIRED and is_expired(approval, now):
        raise ApprovalExpired(
            f"approval {approval.id} expired at {approval.expires_at.isoformat()}"
        )
    return replace(approval, decision=target, decided_by=actor_id, decided_at=now)


def is_claimable(approval: Approval, now: datetime) -> bool:
    return (
        approval.decision == ApprovalDecision.APPROVED
        and not is_expired(approval, now)
        and approval.execution_status == ExecutionStatus.NOT_STARTED
        and approval.tier == ApprovalTier.THREE
        and approval.action_type == ApprovalActionType.GITHUB_DRAFT_PR
    )


def verify_action_hash(approval: Approval) -> None:
    if compute_action_hash(approval.action_payload) != approval.action_hash:
        raise ApprovalPayloadMismatch(
            f"action payload does not match hash for approval {approval.id}"
        )


__all__ = [
    "Approval",
    "ApprovalActionType",
    "ApprovalDecision",
    "ApprovalExpired",
    "ApprovalHistoryEntry",
    "ApprovalPayloadMismatch",
    "ApprovalTier",
    "ExecutionStatus",
    "InvalidApprovalTransition",
    "can_transition",
    "compute_action_hash",
    "is_claimable",
    "is_expired",
    "transition",
    "verify_action_hash",
]
