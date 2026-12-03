from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from schemadrift.agent.approvals import ApprovalAccessDenied, decide
from schemadrift.agent.sandbox_flow import SandboxResult, approval_view, resume_sandbox
from schemadrift.api import deps
from schemadrift.api.deps import (
    AuthContext,
    InMemoryAnalysisRepository,
    InMemoryApprovalStore,
    InMemoryEvidenceRepository,
    InMemoryFindingRepository,
    require_auth,
)
from schemadrift.api.routers import analyses
from schemadrift.api.routers import approvals as approvals_router
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus
from schemadrift_core.domain.approval import ApprovalDecision

TENANT_A = uuid4()
ACTOR_A = uuid4()
ACTOR_B = uuid4()
TENANT_B = uuid4()
PROJECT = uuid4()
PROFILE = uuid4()
SNAPSHOT = uuid4()

_MIGRATION = b"ALTER TABLE users DROP COLUMN legacy;\n"


class FakeObjectStore:
    def __init__(self) -> None:
        self._objects: dict[tuple[str, str], bytes] = {}

    def put_object(
        self,
        tenant_id: str,
        artifact_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> deps.ObjectRef:
        self._objects[(tenant_id, artifact_key)] = data
        return deps.ObjectRef(tenant_id=tenant_id, artifact_key=artifact_key)

    def get_object(self, ref: deps.ObjectRef) -> bytes:
        return self._objects[(ref.tenant_id, ref.artifact_key)]

    def delete_object(self, ref: deps.ObjectRef) -> None:
        return None

    def signed_url(self, ref: deps.ObjectRef, *, expires_seconds: int = 300) -> str:
        return ""


class SimulatingUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def set_tenant_context(self, context: deps.TenantContext) -> None:
        return None

    def clear_tenant_context(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def notify(self, request: Any, destinations: Any) -> None:
        self.sent.append(request)


class RecordingRunner:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def run(self, **kwargs: Any) -> SandboxResult:
        self.calls.append(kwargs)
        return SandboxResult(status="succeeded", plan={"ok": True})


def _app(
    repo: InMemoryAnalysisRepository,
    approvals: InMemoryApprovalStore,
    auth: AuthContext,
    runner: RecordingRunner | None = None,
) -> FastAPI:
    app = FastAPI()
    app.include_router(analyses.router)
    app.include_router(approvals_router.router)
    app.dependency_overrides[require_auth] = lambda: auth
    app.dependency_overrides[deps.get_object_store] = lambda: FakeObjectStore()
    app.dependency_overrides[deps.get_analysis_repo] = lambda: repo
    app.dependency_overrides[deps.get_uow] = lambda: SimulatingUnitOfWork()
    app.dependency_overrides[deps.get_finding_repo] = lambda: InMemoryFindingRepository()
    app.dependency_overrides[deps.get_evidence_repo] = lambda: InMemoryEvidenceRepository()
    app.dependency_overrides[deps.get_approval_store] = lambda: approvals
    app.dependency_overrides[deps.get_idempotency_store] = lambda: app.state.idempotency
    app.dependency_overrides[deps.get_audit_ref_store] = lambda: app.state.audit_refs
    app.dependency_overrides[deps.get_notifier] = lambda: FakeNotifier()
    app.dependency_overrides[deps.get_sandbox_runner] = lambda: runner or RecordingRunner()
    app.dependency_overrides[deps.get_parser] = lambda: deps.DefaultParser()
    app.dependency_overrides[deps.get_reference_directory] = lambda: deps.ReferenceDirectory(
        profile_ids={PROFILE},
        snapshot_ids={SNAPSHOT},
        profile_revisions={PROFILE: 1},
        snapshot_commits={SNAPSHOT: "b" * 40},
    )
    app.state.idempotency = deps.InMemoryIdempotencyStore()
    app.state.audit_refs = deps.InMemoryAuditRefStore()
    return app


def _queued_run(tenant_id: UUID, analysis_id: UUID) -> AnalysisRun:
    now = datetime.now(UTC)
    return AnalysisRun(
        tenant_id=tenant_id,
        id=analysis_id,
        project_id=PROJECT,
        database_profile_id=PROFILE,
        repository_snapshot_id=SNAPSHOT,
        requested_by=ACTOR_A,
        migration_artifact_ref=f"{analysis_id}/migration.sql",
        migration_sha256=b"\x00" * 32,
        parser_version="1.0.0",
        rule_set_version="1.0.0",
        model_config_version="1.0.0",
        postgres_server_version="18.7",
        thread_id=f"{tenant_id}:{analysis_id}",
        status=AnalysisStatus.QUEUED,
        created_at=now,
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={},
    )


def _submit(client: TestClient, *, key: str | None = None) -> Any:
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(
        "/analyses",
        files={"migration": ("migration.sql", _MIGRATION, "application/sql")},
        data={
            "project_id": str(PROJECT),
            "database_profile_id": str(PROFILE),
            "repository_snapshot_id": str(SNAPSHOT),
        },
        headers=headers,
    )


def test_cancel_transitions_to_cancelled() -> None:
    repo = InMemoryAnalysisRepository()
    approvals = InMemoryApprovalStore()
    analysis_id = uuid4()
    repo.add(_queued_run(TENANT_A, analysis_id))
    client = TestClient(_app(repo, approvals, AuthContext(TENANT_A, ACTOR_A)))

    cancelled = client.post(f"/analyses/{analysis_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == AnalysisStatus.CANCELLED.value

    fetched = client.get(f"/analyses/{analysis_id}")
    assert fetched.json()["status"] == AnalysisStatus.CANCELLED.value


def test_idempotent_create_returns_same_run() -> None:
    repo = InMemoryAnalysisRepository()
    approvals = InMemoryApprovalStore()
    client = TestClient(_app(repo, approvals, AuthContext(TENANT_A, ACTOR_A)))

    first = _submit(client, key="abc")
    second = _submit(client, key="abc")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["analysis_id"] == second.json()["analysis_id"]


def test_sandbox_requires_approval_before_running() -> None:
    repo = InMemoryAnalysisRepository()
    approvals = InMemoryApprovalStore()
    runner = RecordingRunner()
    client = TestClient(_app(repo, approvals, AuthContext(TENANT_A, ACTOR_A), runner))
    approver = TestClient(_app(repo, approvals, AuthContext(TENANT_A, ACTOR_B), runner))
    analysis_id = _submit(client).json()["analysis_id"]

    requested = client.post(
        f"/analyses/{analysis_id}/sandbox",
        json={
            "action_type": "sandbox_create",
            "fixture_id": "synthetic",
            "postgres_image_digest": "sha256:deadbeef",
            "resource_limits": {"cpu": 2, "memory_mb": 4096},
        },
    )
    assert requested.status_code == 200
    assert requested.json()["status"] == AnalysisStatus.AWAITING_APPROVAL.value
    approval_id = requested.json()["approval"]["approval_id"]
    assert runner.calls == []

    resumed = client.post(f"/analyses/{analysis_id}/sandbox/resume?approval_id={approval_id}")
    assert resumed.status_code == 200
    assert resumed.json()["approval_status"] == ApprovalDecision.PENDING.value
    assert runner.calls == []

    decided = approver.post(
        f"/approvals/{approval_id}/decision",
        json={"decision": ApprovalDecision.APPROVED.value},
    )
    assert decided.status_code == 200

    resumed_after = client.post(f"/analyses/{analysis_id}/sandbox/resume?approval_id={approval_id}")
    assert resumed_after.status_code == 200
    assert resumed_after.json()["sandbox_status"] == "succeeded"
    assert len(runner.calls) == 1


def test_approval_screen_view_lists_caps_and_cost() -> None:
    repo = InMemoryAnalysisRepository()
    approvals = InMemoryApprovalStore()
    client = TestClient(_app(repo, approvals, AuthContext(TENANT_A, ACTOR_A)))
    analysis_id = _submit(client).json()["analysis_id"]
    approval_id = client.post(
        f"/analyses/{analysis_id}/sandbox",
        json={
            "action_type": "sandbox_apply",
            "fixture_id": "synthetic",
            "postgres_image_digest": "sha256:cafe",
            "resource_limits": {"cpu": 2, "memory_mb": 4096},
            "expected_cost_micro_usd": 1200,
        },
    ).json()["approval"]["approval_id"]

    view = client.get(f"/approvals/{approval_id}")
    assert view.status_code == 200
    body = view.json()
    assert body["postgres_image_digest"] == "sha256:cafe"
    assert body["resource_limits"]["cpu"] == 2
    assert body["expected_cost_micro_usd"] == 1200
    assert body["expires_at"] > body["requested_at"]


def test_cross_tenant_approval_screen_is_404() -> None:
    repo = InMemoryAnalysisRepository()
    approvals = InMemoryApprovalStore()
    owner = TestClient(_app(repo, approvals, AuthContext(TENANT_A, ACTOR_A)))
    analysis_id = _submit(owner).json()["analysis_id"]
    approval_id = owner.post(
        f"/analyses/{analysis_id}/sandbox",
        json={
            "action_type": "sandbox_create",
            "fixture_id": "synthetic",
            "postgres_image_digest": "sha256:beef",
            "resource_limits": {"cpu": 2},
        },
    ).json()["approval"]["approval_id"]

    attacker = TestClient(_app(repo, approvals, AuthContext(TENANT_B, ACTOR_B)))
    denied = attacker.get(f"/approvals/{approval_id}")
    missing = attacker.get(f"/approvals/{uuid4()}")
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json()


def test_resume_sandbox_reauthorizes_before_running() -> None:
    approvals = InMemoryApprovalStore()
    notifier = FakeNotifier()
    state: dict[str, Any] = {
        "tenant_id": TENANT_A,
        "analysis_id": uuid4(),
        "requested_by": ACTOR_A,
        "action_type": "sandbox_create",
        "fixture_id": "synthetic",
        "postgres_image_digest": "sha256:1",
        "resource_limits": {"cpu": 2},
    }
    import asyncio

    from schemadrift.agent.sandbox_flow import create_sandbox_approval

    approval = asyncio.run(create_sandbox_approval(state, approvals, notifier))
    decide(
        store=approvals,
        tenant_id=TENANT_A,
        approval_id=approval.id,
        actor_id=ACTOR_B,
        decision=ApprovalDecision.APPROVED,
    )

    class DenyingAuthorizer:
        def authorize(self, **kwargs: Any) -> None:
            raise ApprovalAccessDenied("role revoked")

    runner = RecordingRunner()
    result = resume_sandbox(
        {"tenant_id": TENANT_A, "analysis_id": state["analysis_id"], "approval_id": approval.id},
        approvals,
        runner,
        DenyingAuthorizer(),
    )
    assert result["approval_status"] == ApprovalDecision.APPROVED.value
    assert runner.calls == []


def test_resume_sandbox_rejects_expired() -> None:
    approvals = InMemoryApprovalStore()
    state: dict[str, Any] = {
        "tenant_id": TENANT_A,
        "analysis_id": uuid4(),
        "requested_by": ACTOR_A,
        "action_type": "sandbox_create",
        "fixture_id": "synthetic",
        "postgres_image_digest": "sha256:2",
        "resource_limits": {"cpu": 2},
    }
    import asyncio

    from schemadrift.agent.sandbox_flow import create_sandbox_approval

    approval = asyncio.run(create_sandbox_approval(state, approvals, FakeNotifier()))
    decide(
        store=approvals,
        tenant_id=TENANT_A,
        approval_id=approval.id,
        actor_id=ACTOR_B,
        decision=ApprovalDecision.APPROVED,
    )
    future = datetime.now(UTC) + timedelta(hours=25)
    runner = RecordingRunner()
    result = resume_sandbox(
        {"tenant_id": TENANT_A, "analysis_id": state["analysis_id"], "approval_id": approval.id},
        approvals,
        runner,
        now=future,
    )
    assert result["approval_status"] == ApprovalDecision.EXPIRED.value
    assert runner.calls == []


def test_approval_view_is_json_serializable() -> None:
    approvals = InMemoryApprovalStore()
    state: dict[str, Any] = {
        "tenant_id": TENANT_A,
        "analysis_id": uuid4(),
        "requested_by": ACTOR_A,
        "action_type": "save_proposal",
        "fixture_id": "synthetic",
        "postgres_image_digest": "sha256:3",
        "resource_limits": {"cpu": 1},
    }
    import asyncio

    from schemadrift.agent.sandbox_flow import create_sandbox_approval

    approval = asyncio.run(create_sandbox_approval(state, approvals, FakeNotifier()))
    view = approval_view(approval)
    assert isinstance(view["approval_id"], str)
    assert isinstance(view["tier"], int)
