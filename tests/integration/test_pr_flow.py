from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from schemadrift.agent.checkpointer import (
    CheckpointAccessDenied,
    TenantAwareCheckpointer,
    build_thread_id,
)
from schemadrift.agent.graph import (
    AmbiguousExternalOutcome,
    ApprovalAccessDenied,
    InMemoryApprovalStore,
    RequesterCannotDecide,
    build_graph,
    decide,
)
from schemadrift.application.notifications import NotificationRequest, Notifier
from schemadrift.application.pr import generate_draft_pr
from schemadrift.infrastructure.github import InMemoryGitHubDraftPublisher
from schemadrift_core.analysis.proposal import MigrationProposal, ProposalStage, RecoveryMode
from schemadrift_core.application.ports.github import DraftPullRequest
from schemadrift_core.domain.approval import ApprovalDecision, ExecutionStatus

TENANT_A = uuid4()
TENANT_B = uuid4()
ANALYSIS_A = uuid4()
REQUESTER = uuid4()
APPROVER = uuid4()

_INSTALLATION = "install-1"
_OWNER = "acme"
_REPO = "widgets"
_BASE = "main"


class SetAuthorizer:
    def __init__(self, pairs: set[tuple[UUID, UUID]]) -> None:
        self._pairs = pairs

    def authorize(self, tenant_id: UUID, analysis_id: UUID) -> None:
        if (tenant_id, analysis_id) not in self._pairs:
            raise CheckpointAccessDenied("unknown or cross-tenant analysis")


class RecordingSink:
    def __init__(self) -> None:
        self.requests: list[NotificationRequest] = []

    async def deliver(self, request: NotificationRequest) -> None:
        self.requests.append(request)


class RecordingPublisher:
    def __init__(self) -> None:
        self._inner = InMemoryGitHubDraftPublisher()
        self.pull_requests: list[DraftPullRequest] = []

    @property
    def calls(self) -> tuple[Any, ...]:
        return self._inner.calls

    async def create_draft_pull_request(
        self,
        *,
        installation_id: str,
        owner: str,
        repo: str,
        base_branch: str,
        head_branch: str,
        title: str,
        body: str,
        idempotency_key: str,
    ) -> DraftPullRequest:
        pull_request = await self._inner.create_draft_pull_request(
            installation_id=installation_id,
            owner=owner,
            repo=repo,
            base_branch=base_branch,
            head_branch=head_branch,
            title=title,
            body=body,
            idempotency_key=idempotency_key,
        )
        self.pull_requests.append(pull_request)
        return pull_request


def _report() -> dict[str, Any]:
    return {
        "analysis_id": str(ANALYSIS_A),
        "status": "complete",
        "overall_risk": "medium",
        "summary": {"findings": 1},
        "findings": [
            {
                "id": "f1",
                "severity": "high",
                "title": "drop referenced column",
                "rule_id": "R1",
                "evidence_ids": ["e1"],
            }
        ],
        "evidence": [{"id": "e1"}],
    }


def _proposal() -> MigrationProposal:
    return MigrationProposal(
        stages=(
            ProposalStage(
                order=1,
                name="expand",
                description="additive change",
                compatibility=("old and new both work",),
                validation=("sandbox applies cleanly",),
            ),
        ),
        compatibility_window="both versions until contract",
        dual_read_write=("read new with fallback",),
        backfill=("bounded batches",),
        cleanup=("remove dual-write",),
        risks=("none",),
        recovery=RecoveryMode.REVERSIBLE,
        rollback_note="manual and reviewed",
    )


def _artifacts() -> Any:
    return generate_draft_pr(_report(), _proposal(), repo=f"{_OWNER}/{_REPO}", base_branch=_BASE)


def _state() -> dict[str, Any]:
    artifacts = _artifacts()
    return {
        "tenant_id": TENANT_A,
        "analysis_id": ANALYSIS_A,
        "installation_id": _INSTALLATION,
        "owner": _OWNER,
        "repo": _REPO,
        "base_branch": _BASE,
        "branch_name": artifacts.branch_name,
        "title": artifacts.title,
        "body": artifacts.body,
        "migration_sql": artifacts.migration_sql,
        "report": _report(),
        "requested_by": REQUESTER,
        "proposal_id": None,
    }


def _config(tenant_id: UUID, analysis_id: UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": build_thread_id(tenant_id, analysis_id)}}


def _wire(
    store: InMemoryApprovalStore,
    publisher: RecordingPublisher,
    notifier: Notifier,
    saver: InMemorySaver,
) -> Any:
    checkpointer = TenantAwareCheckpointer(saver, SetAuthorizer({(TENANT_A, ANALYSIS_A)}))
    return build_graph(
        checkpointer=checkpointer, publisher=publisher, notifier=notifier, store=store
    )


def _pending_approval_id(result: dict[str, Any]) -> UUID:
    interrupts = result["__interrupt__"]
    value = interrupts[0].value
    return UUID(value["approval_id"])


def test_interrupt_precedes_any_external_call() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), InMemorySaver())

    result = asyncio.run(graph.ainvoke(_state(), _config(TENANT_A, ANALYSIS_A)))

    assert result["__interrupt__"]
    assert publisher.calls == ()
    approval_id = _pending_approval_id(result)
    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.decision is ApprovalDecision.PENDING


def test_approve_then_resume_creates_single_draft_pr() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    saver = InMemorySaver()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), saver)
    config = _config(TENANT_A, ANALYSIS_A)

    pending = asyncio.run(graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)
    assert publisher.calls == ()

    decide(
        store=store,
        tenant_id=TENANT_A,
        approval_id=approval_id,
        actor_id=APPROVER,
        decision=ApprovalDecision.APPROVED,
    )

    final = asyncio.run(graph.ainvoke(Command(resume="approved"), config))

    assert len(publisher.calls) == 1
    assert len(publisher.pull_requests) == 1
    pull_request = publisher.pull_requests[0]
    assert pull_request.draft is True
    assert pull_request.url
    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.execution_status is ExecutionStatus.SUCCEEDED
    assert approval.external_resource_id == pull_request.id
    assert approval.external_resource_url == pull_request.url
    assert final["external_resource_url"] == pull_request.url

    artifacts = _artifacts()
    assert "name: ci" in artifacts.ci_workflow
    assert any(path == ".github/workflows/ci.yml" for path, _ in artifacts.files)


def test_restart_resume_yields_same_pr_without_duplicate() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    saver = InMemorySaver()
    config = _config(TENANT_A, ANALYSIS_A)

    first_graph = _wire(store, publisher, Notifier(in_app_sink=sink), saver)
    pending = asyncio.run(first_graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)
    decide(
        store=store,
        tenant_id=TENANT_A,
        approval_id=approval_id,
        actor_id=APPROVER,
        decision=ApprovalDecision.APPROVED,
    )

    restarted = _wire(store, publisher, Notifier(in_app_sink=sink), saver)
    asyncio.run(restarted.ainvoke(Command(resume="approved"), config))
    first_pr = publisher.pull_requests[0]

    asyncio.run(restarted.ainvoke(Command(resume="approved"), config))

    assert len(publisher.pull_requests) == 1
    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.external_resource_id == first_pr.id


def test_payload_change_after_approval_invalidates_without_write() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), InMemorySaver())
    config = _config(TENANT_A, ANALYSIS_A)

    pending = asyncio.run(graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)
    decide(
        store=store,
        tenant_id=TENANT_A,
        approval_id=approval_id,
        actor_id=APPROVER,
        decision=ApprovalDecision.APPROVED,
    )

    approved = store.get(TENANT_A, approval_id)
    assert approved is not None
    tampered = replace(approved, action_payload={**approved.action_payload, "title": "changed"})
    store.put(tampered)

    asyncio.run(graph.ainvoke(Command(resume="approved"), config))

    assert publisher.calls == ()
    invalidated = store.get(TENANT_A, approval_id)
    assert invalidated is not None
    assert invalidated.decision is ApprovalDecision.INVALIDATED


def test_expired_approval_is_marked_expired_without_write() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), InMemorySaver())
    config = _config(TENANT_A, ANALYSIS_A)
    now = datetime.now(UTC)

    pending = asyncio.run(graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)

    current = store.get(TENANT_A, approval_id)
    assert current is not None
    expired = replace(
        current,
        requested_at=now - timedelta(hours=2),
        expires_at=now - timedelta(hours=1),
    )
    store.put(expired)

    asyncio.run(graph.ainvoke(Command(resume="approved"), config))

    assert publisher.calls == ()
    marked = store.get(TENANT_A, approval_id)
    assert marked is not None
    assert marked.decision is ApprovalDecision.EXPIRED


def test_requester_cannot_approve_own_request() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), InMemorySaver())

    pending = asyncio.run(graph.ainvoke(_state(), _config(TENANT_A, ANALYSIS_A)))
    approval_id = _pending_approval_id(pending)

    with pytest.raises(RequesterCannotDecide):
        decide(
            store=store,
            tenant_id=TENANT_A,
            approval_id=approval_id,
            actor_id=REQUESTER,
            decision=ApprovalDecision.APPROVED,
        )

    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.decision is ApprovalDecision.PENDING
    assert publisher.calls == ()


def test_notifier_fires_on_pending() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), InMemorySaver())

    asyncio.run(graph.ainvoke(_state(), _config(TENANT_A, ANALYSIS_A)))

    assert len(sink.requests) == 1
    assert sink.requests[0].tenant_id == TENANT_A


def test_cross_tenant_decide_is_non_enumerating() -> None:
    store = InMemoryApprovalStore()
    publisher = RecordingPublisher()
    sink = RecordingSink()
    graph = _wire(store, publisher, Notifier(in_app_sink=sink), InMemorySaver())

    pending = asyncio.run(graph.ainvoke(_state(), _config(TENANT_A, ANALYSIS_A)))
    approval_id = _pending_approval_id(pending)

    with pytest.raises(ApprovalAccessDenied):
        decide(
            store=store,
            tenant_id=TENANT_B,
            approval_id=approval_id,
            actor_id=APPROVER,
            decision=ApprovalDecision.APPROVED,
        )

    assert store.get(TENANT_B, approval_id) is None
    assert publisher.calls == ()


class AmbiguousPublisher:
    def __init__(self) -> None:
        self.calls = 0

    async def create_draft_pull_request(self, **kwargs: Any) -> DraftPullRequest:
        self.calls += 1
        raise AmbiguousExternalOutcome("timeout after possible side effect")


class RecordingReconciler:
    def __init__(self, result: DraftPullRequest | None) -> None:
        self._result = result
        self.calls = 0

    def reconcile(
        self, approval: Any, *, installation_id: str, owner: str, repo: str
    ) -> DraftPullRequest | None:
        self.calls += 1
        return self._result


def _wire_ambiguous(
    store: InMemoryApprovalStore,
    publisher: Any,
    notifier: Notifier,
    saver: InMemorySaver,
    reconciler: Any = None,
) -> Any:
    checkpointer = TenantAwareCheckpointer(saver, SetAuthorizer({(TENANT_A, ANALYSIS_A)}))
    return build_graph(
        checkpointer=checkpointer,
        publisher=publisher,
        notifier=notifier,
        store=store,
        reconciler=reconciler,
    )


def test_ambiguous_outcome_marks_uncertain_without_reconciler() -> None:
    store = InMemoryApprovalStore()
    publisher = AmbiguousPublisher()
    graph = _wire_ambiguous(store, publisher, Notifier(in_app_sink=RecordingSink()), InMemorySaver())
    config = _config(TENANT_A, ANALYSIS_A)

    pending = asyncio.run(graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)
    decide(
        store=store,
        tenant_id=TENANT_A,
        approval_id=approval_id,
        actor_id=APPROVER,
        decision=ApprovalDecision.APPROVED,
    )

    asyncio.run(graph.ainvoke(Command(resume="approved"), config))

    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.execution_status is ExecutionStatus.UNCERTAIN
    assert publisher.calls == 1


def test_ambiguous_outcome_reconciles_to_success() -> None:
    store = InMemoryApprovalStore()
    publisher = AmbiguousPublisher()
    resolved = DraftPullRequest(id="pr-rec", number=9, url="https://x/9", draft=True, node_id="n9")
    reconciler = RecordingReconciler(resolved)
    graph = _wire_ambiguous(
        store, publisher, Notifier(in_app_sink=RecordingSink()), InMemorySaver(), reconciler
    )
    config = _config(TENANT_A, ANALYSIS_A)

    pending = asyncio.run(graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)
    decide(
        store=store,
        tenant_id=TENANT_A,
        approval_id=approval_id,
        actor_id=APPROVER,
        decision=ApprovalDecision.APPROVED,
    )

    asyncio.run(graph.ainvoke(Command(resume="approved"), config))

    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.execution_status is ExecutionStatus.SUCCEEDED
    assert approval.external_resource_id == "pr-rec"
    assert reconciler.calls == 1


def test_ambiguous_outcome_reconciler_finds_nothing_stays_uncertain() -> None:
    store = InMemoryApprovalStore()
    publisher = AmbiguousPublisher()
    reconciler = RecordingReconciler(None)
    graph = _wire_ambiguous(
        store, publisher, Notifier(in_app_sink=RecordingSink()), InMemorySaver(), reconciler
    )
    config = _config(TENANT_A, ANALYSIS_A)

    pending = asyncio.run(graph.ainvoke(_state(), config))
    approval_id = _pending_approval_id(pending)
    decide(
        store=store,
        tenant_id=TENANT_A,
        approval_id=approval_id,
        actor_id=APPROVER,
        decision=ApprovalDecision.APPROVED,
    )

    asyncio.run(graph.ainvoke(Command(resume="approved"), config))

    approval = store.get(TENANT_A, approval_id)
    assert approval is not None
    assert approval.execution_status is ExecutionStatus.UNCERTAIN
    assert reconciler.calls == 1
