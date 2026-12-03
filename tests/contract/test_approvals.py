from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from schemadrift.agent.approvals import InMemoryApprovalStore
from schemadrift.api.deps import get_approval_store, require_auth
from schemadrift.main import app
from schemadrift_core.domain.approval import (
    Approval,
    ApprovalActionType,
    ApprovalDecision,
    ApprovalTier,
    ExecutionStatus,
    compute_action_hash,
)

TENANT = uuid4()
REQUESTER = uuid4()
APPROVER = uuid4()


def _approval(tenant_id: UUID, requested_by: UUID) -> Approval:
    now = datetime.now(UTC)
    payload = {"repo": "acme/widgets"}
    return Approval(
        tenant_id=tenant_id,
        id=uuid4(),
        analysis_id=uuid4(),
        proposal_id=None,
        action_type=ApprovalActionType.GITHUB_DRAFT_PR,
        tier=ApprovalTier.THREE,
        action_payload=payload,
        action_hash=compute_action_hash(payload),
        requested_by=requested_by,
        decided_by=None,
        decision=ApprovalDecision.PENDING,
        requested_at=now,
        decided_at=None,
        expires_at=now + timedelta(hours=24),
        idempotency_key="idem-1",
        execution_status=ExecutionStatus.NOT_STARTED,
        external_resource_id=None,
        external_resource_url=None,
    )


def _client(store: InMemoryApprovalStore, *, tenant: UUID, actor: UUID) -> TestClient:
    def override_store() -> InMemoryApprovalStore:
        return store

    def override_auth() -> object:
        return _Auth(tenant, actor)

    app.dependency_overrides[get_approval_store] = override_store
    app.dependency_overrides[require_auth] = override_auth
    return TestClient(app)


class _Auth:
    def __init__(self, tenant_id: UUID, actor_id: UUID) -> None:
        self.tenant_id = tenant_id
        self.actor_id = actor_id


def teardown_function() -> None:
    app.dependency_overrides.clear()


def test_approve_persists_decision() -> None:
    store = InMemoryApprovalStore()
    approval = _approval(TENANT, REQUESTER)
    store.put(approval)
    client = _client(store, tenant=TENANT, actor=APPROVER)

    response = client.post(
        f"/approvals/{approval.id}/decision", json={"decision": "approved"}
    )

    assert response.status_code == 200
    assert response.json()["decision"] == "approved"
    assert store.get(TENANT, approval.id).decision is ApprovalDecision.APPROVED


def test_requester_cannot_decide_own_approval() -> None:
    store = InMemoryApprovalStore()
    approval = _approval(TENANT, REQUESTER)
    store.put(approval)
    client = _client(store, tenant=TENANT, actor=REQUESTER)

    response = client.post(
        f"/approvals/{approval.id}/decision", json={"decision": "approved"}
    )

    assert response.status_code == 403


def test_cross_tenant_decision_is_non_enumerating() -> None:
    store = InMemoryApprovalStore()
    approval = _approval(TENANT, REQUESTER)
    store.put(approval)
    client = _client(store, tenant=uuid4(), actor=APPROVER)

    response = client.post(
        f"/approvals/{approval.id}/decision", json={"decision": "approved"}
    )

    assert response.status_code == 404


def test_unknown_field_is_rejected() -> None:
    store = InMemoryApprovalStore()
    approval = _approval(TENANT, REQUESTER)
    store.put(approval)
    client = _client(store, tenant=TENANT, actor=APPROVER)

    response = client.post(
        f"/approvals/{approval.id}/decision",
        json={"decision": "approved", "extra": True},
    )

    assert response.status_code == 422