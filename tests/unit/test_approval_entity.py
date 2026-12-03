from __future__ import annotations

import hashlib
import json
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import pytest

from schemadrift_core.domain.approval import (
    Approval,
    ApprovalActionType,
    ApprovalDecision,
    ApprovalExpired,
    ApprovalHistoryEntry,
    ApprovalPayloadMismatch,
    ApprovalTier,
    ExecutionStatus,
    InvalidApprovalTransition,
    can_transition,
    compute_action_hash,
    is_claimable,
    is_expired,
    transition,
    verify_action_hash,
)

_PAYLOAD: dict[str, Any] = {
    "repository": "acme/api",
    "branch": "feature/login",
    "diff_sha256": "deadbeef",
}
_REQUESTED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
_EXPIRES_AT = _REQUESTED_AT + timedelta(hours=24)
_NOW = datetime(2026, 12, 2, 13, 0, tzinfo=UTC)


def _make_approval(**overrides: Any) -> Approval:
    payload = overrides.pop("action_payload", _PAYLOAD)
    action_hash = overrides.pop("action_hash", compute_action_hash(payload))
    defaults: dict[str, Any] = {
        "tenant_id": uuid4(),
        "id": uuid4(),
        "analysis_id": uuid4(),
        "proposal_id": None,
        "action_type": ApprovalActionType.GITHUB_DRAFT_PR,
        "tier": ApprovalTier.THREE,
        "action_payload": payload,
        "action_hash": action_hash,
        "requested_by": uuid4(),
        "decided_by": None,
        "decision": ApprovalDecision.PENDING,
        "requested_at": _REQUESTED_AT,
        "decided_at": None,
        "expires_at": _EXPIRES_AT,
        "idempotency_key": "idem-key-1",
        "execution_status": ExecutionStatus.NOT_STARTED,
        "external_resource_id": None,
        "external_resource_url": None,
    }
    defaults.update(overrides)
    return Approval(**defaults)


def test_valid_construction() -> None:
    approval = _make_approval()
    assert approval.action_type is ApprovalActionType.GITHUB_DRAFT_PR
    assert approval.tier is ApprovalTier.THREE
    assert approval.decision is ApprovalDecision.PENDING
    assert approval.execution_status is ExecutionStatus.NOT_STARTED
    assert approval.proposal_id is None
    assert approval.decided_by is None
    assert approval.action_hash == compute_action_hash(_PAYLOAD)


def test_requested_at_rejects_naive() -> None:
    with pytest.raises(ValueError):
        replace(_make_approval(), requested_at=datetime(2026, 12, 2, 12, 0))


def test_requested_at_rejects_non_utc_offset() -> None:
    offset = timezone(timedelta(hours=2))
    with pytest.raises(ValueError):
        replace(_make_approval(), requested_at=datetime(2026, 12, 2, 12, 0, tzinfo=offset))


def test_expires_at_rejects_naive() -> None:
    with pytest.raises(ValueError):
        replace(_make_approval(), expires_at=datetime(2026, 12, 3, 12, 0))


def test_decided_at_rejects_non_utc_offset() -> None:
    offset = timezone(timedelta(hours=-5))
    with pytest.raises(ValueError):
        replace(_make_approval(), decided_at=datetime(2026, 12, 2, 12, 0, tzinfo=offset))


def test_expires_at_must_be_after_requested_at() -> None:
    with pytest.raises(ValueError):
        replace(_make_approval(), expires_at=_REQUESTED_AT)
    with pytest.raises(ValueError):
        replace(_make_approval(), expires_at=_REQUESTED_AT - timedelta(seconds=1))


def test_empty_action_hash_raises() -> None:
    with pytest.raises(ValueError):
        replace(_make_approval(), action_hash=b"")


def test_empty_idempotency_key_raises() -> None:
    with pytest.raises(ValueError):
        replace(_make_approval(), idempotency_key="")


def test_tier_must_be_two_or_three() -> None:
    with pytest.raises(ValueError):
        replace(_make_approval(), tier=1)
    with pytest.raises(ValueError):
        replace(_make_approval(), tier=4)


def test_compute_action_hash_is_deterministic() -> None:
    first = compute_action_hash({"b": 1, "a": 2})
    second = compute_action_hash({"a": 2, "b": 1})
    assert first == second
    assert len(first) == 32


def test_compute_action_hash_matches_audit_canonicalization() -> None:
    payload: dict[str, Any] = {"z": "café", "a": [1, 2, 3], "nested": {"k": True}}
    expected = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    ).digest()
    assert compute_action_hash(payload) == expected


def test_legal_transitions_from_pending() -> None:
    for target in (
        ApprovalDecision.APPROVED,
        ApprovalDecision.REJECTED,
        ApprovalDecision.EXPIRED,
        ApprovalDecision.INVALIDATED,
    ):
        assert can_transition(ApprovalDecision.PENDING, target) is True


def test_transition_returns_new_instance() -> None:
    approval = _make_approval()
    actor = uuid4()
    updated = transition(approval, ApprovalDecision.APPROVED, actor_id=actor, now=_NOW)
    assert updated.decision is ApprovalDecision.APPROVED
    assert updated.decided_by == actor
    assert updated.decided_at == _NOW
    assert approval.decision is ApprovalDecision.PENDING
    assert approval.decided_by is None
    assert approval.decided_at is None


def test_illegal_transition_raises() -> None:
    rejected = replace(_make_approval(), decision=ApprovalDecision.REJECTED)
    with pytest.raises(InvalidApprovalTransition):
        transition(rejected, ApprovalDecision.APPROVED, actor_id=uuid4(), now=_NOW)
    pending = _make_approval()
    with pytest.raises(InvalidApprovalTransition):
        transition(pending, ApprovalDecision.PENDING, actor_id=uuid4(), now=_NOW)


def test_transition_after_expiry_raises() -> None:
    approval = _make_approval()
    after = _EXPIRES_AT + timedelta(seconds=1)
    with pytest.raises(ApprovalExpired):
        transition(approval, ApprovalDecision.APPROVED, actor_id=uuid4(), now=after)


def test_transition_to_expired_after_expiry_is_allowed() -> None:
    approval = _make_approval()
    after = _EXPIRES_AT + timedelta(seconds=1)
    updated = transition(approval, ApprovalDecision.EXPIRED, actor_id=uuid4(), now=after)
    assert updated.decision is ApprovalDecision.EXPIRED


def test_is_expired_true_after_expiry() -> None:
    approval = _make_approval()
    assert is_expired(approval, _REQUESTED_AT) is False
    assert is_expired(approval, _EXPIRES_AT - timedelta(seconds=1)) is False
    assert is_expired(approval, _EXPIRES_AT) is True
    assert is_expired(approval, _EXPIRES_AT + timedelta(seconds=1)) is True


def test_is_claimable_only_for_approved_unexpired_tier3_github_draft_pr() -> None:
    approved = replace(_make_approval(), decision=ApprovalDecision.APPROVED)
    assert is_claimable(approved, _NOW) is True
    assert is_claimable(_make_approval(), _NOW) is False
    assert is_claimable(replace(approved, tier=ApprovalTier.TWO), _NOW) is False
    assert (
        is_claimable(replace(approved, action_type=ApprovalActionType.SANDBOX_CREATE), _NOW)
        is False
    )
    assert (
        is_claimable(replace(approved, execution_status=ExecutionStatus.IN_PROGRESS), _NOW) is False
    )
    assert is_claimable(approved, _EXPIRES_AT + timedelta(seconds=1)) is False


def test_approval_is_immutable() -> None:
    approval = _make_approval()
    with pytest.raises(FrozenInstanceError):
        approval.decision = ApprovalDecision.APPROVED  # type: ignore[misc]


def test_verify_action_hash_passes_and_raises() -> None:
    approval = _make_approval()
    verify_action_hash(approval)
    mismatch = replace(approval, action_hash=b"\x00" * 32)
    with pytest.raises(ApprovalPayloadMismatch):
        verify_action_hash(mismatch)


def test_action_type_value_set_matches_migration() -> None:
    assert {member.value for member in ApprovalActionType} == {
        "sandbox_create",
        "sandbox_apply",
        "save_proposal",
        "github_draft_pr",
    }


def test_decision_value_set_matches_migration() -> None:
    assert {member.value for member in ApprovalDecision} == {
        "pending",
        "approved",
        "rejected",
        "expired",
        "invalidated",
    }


def test_execution_status_value_set_matches_migration() -> None:
    assert {member.value for member in ExecutionStatus} == {
        "not_started",
        "in_progress",
        "succeeded",
        "uncertain",
        "failed",
    }


def test_tier_value_set_matches_migration() -> None:
    assert {int(member) for member in ApprovalTier} == {2, 3}


def test_history_entry_valid_construction() -> None:
    entry = ApprovalHistoryEntry(
        tenant_id=uuid4(),
        approval_id=uuid4(),
        actor_id=uuid4(),
        from_status="pending",
        to_status="approved",
        reason_code=None,
        occurred_at=_NOW,
        action_hash=compute_action_hash(_PAYLOAD),
    )
    assert entry.to_status == "approved"
    assert entry.reason_code is None


def test_history_entry_rejects_naive_occurred_at() -> None:
    entry = ApprovalHistoryEntry(
        tenant_id=uuid4(),
        approval_id=uuid4(),
        actor_id=uuid4(),
        from_status="pending",
        to_status="approved",
        reason_code=None,
        occurred_at=_NOW,
        action_hash=compute_action_hash(_PAYLOAD),
    )
    with pytest.raises(ValueError):
        replace(entry, occurred_at=datetime(2026, 12, 2, 13, 0))


def test_history_entry_is_immutable() -> None:
    entry = ApprovalHistoryEntry(
        tenant_id=uuid4(),
        approval_id=uuid4(),
        actor_id=uuid4(),
        from_status="pending",
        to_status="approved",
        reason_code=None,
        occurred_at=_NOW,
        action_hash=compute_action_hash(_PAYLOAD),
    )
    with pytest.raises(FrozenInstanceError):
        entry.to_status = "rejected"  # type: ignore[misc]


def test_errors_are_value_errors() -> None:
    assert issubclass(InvalidApprovalTransition, ValueError)
    assert issubclass(ApprovalExpired, ValueError)
    assert issubclass(ApprovalPayloadMismatch, ValueError)
