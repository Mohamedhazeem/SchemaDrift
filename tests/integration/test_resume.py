from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from langgraph.checkpoint.base import Checkpoint, CheckpointMetadata, CheckpointTuple

from schemadrift.agent.checkpointer import (
    AnalysisAuthorizer,
    CheckpointAccessDenied,
    TenantAwareCheckpointer,
    build_thread_id,
)
from schemadrift.api.deps import InMemoryAnalysisRepository
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

TENANT_A = uuid4()
ACTOR_A = uuid4()
TENANT_B = uuid4()
ACTOR_B = uuid4()
ANALYSIS_A = uuid4()

_NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


class DictSaver:
    def __init__(self) -> None:
        self.store: dict[str, CheckpointTuple] = {}
        self.get_tuple_calls: list[dict[str, Any]] = []

    def put(
        self,
        config: dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: Any,
    ) -> dict[str, Any]:
        thread_id = config["configurable"]["thread_id"]
        self.store[thread_id] = CheckpointTuple(
            config=config,
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=None,
            pending_writes=[],
        )
        return config

    def get_tuple(self, config: dict[str, Any]) -> CheckpointTuple | None:
        self.get_tuple_calls.append(config)
        thread_id = config["configurable"]["thread_id"]
        return self.store.get(thread_id)


class RepoAuthorizer:
    def __init__(self, repo: InMemoryAnalysisRepository) -> None:
        self._repo = repo

    def authorize(self, tenant_id: UUID, analysis_id: UUID) -> None:
        if self._repo.get_by_tenant_and_id(tenant_id, analysis_id) is None:
            raise CheckpointAccessDenied("unknown or cross-tenant analysis")


def _run(tenant_id: UUID, analysis_id: UUID, status: AnalysisStatus) -> AnalysisRun:
    return AnalysisRun(
        tenant_id=tenant_id,
        id=analysis_id,
        project_id=uuid4(),
        database_profile_id=uuid4(),
        repository_snapshot_id=None,
        requested_by=ACTOR_A,
        migration_artifact_ref=f"{analysis_id}/migration.sql",
        migration_sha256=b"\x00" * 32,
        parser_version="1.0.0",
        rule_set_version="1.0.0",
        model_config_version="1.0.0",
        postgres_server_version="18.7",
        thread_id=build_thread_id(tenant_id, analysis_id),
        status=status,
        created_at=_NOW,
        started_at=_NOW,
        completed_at=None,
        error_code=None,
        coverage={},
    )


def _config(tenant_id: UUID, analysis_id: UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": build_thread_id(tenant_id, analysis_id)}}


def _checkpoint(checkpoint_id: str) -> Checkpoint:
    return Checkpoint(
        v=1,
        id=checkpoint_id,
        ts=_NOW.isoformat(),
        channel_values={},
        channel_versions={},
        versions_seen={},
        updated_channels=[],
    )


def _metadata(*, awaiting_approval: bool = False) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "source": "loop",
        "step": 1,
        "parents": {},
        "run_id": str(uuid4()),
    }
    if awaiting_approval:
        metadata["awaiting_approval"] = True
    return metadata


def _repo_with_a() -> InMemoryAnalysisRepository:
    repo = InMemoryAnalysisRepository()
    repo.add(_run(TENANT_A, ANALYSIS_A, AnalysisStatus.AWAITING_APPROVAL))
    return repo


def test_resume_after_restart_uses_same_tenant_thread() -> None:
    repo = _repo_with_a()
    saver = DictSaver()
    config = _config(TENANT_A, ANALYSIS_A)
    checkpoint = _checkpoint(str(uuid4()))

    first = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))
    first.put(config, checkpoint, _metadata(), {})

    restarted = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))

    resumed = restarted.get_tuple(config)

    assert resumed is not None
    assert resumed.checkpoint == checkpoint
    assert restarted.authorize_thread(config) == (TENANT_A, ANALYSIS_A)


def test_resume_with_persisted_approval_state() -> None:
    repo = _repo_with_a()
    saver = DictSaver()
    config = _config(TENANT_A, ANALYSIS_A)
    checkpoint = _checkpoint(str(uuid4()))

    first = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))
    first.put(config, checkpoint, _metadata(awaiting_approval=True), {})

    restarted = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))
    resumed = restarted.get_tuple(config)

    assert resumed is not None
    assert resumed.metadata["awaiting_approval"] is True


def test_resume_wrong_tenant_is_non_enumerating() -> None:
    repo = _repo_with_a()
    saver = DictSaver()
    config_a = _config(TENANT_A, ANALYSIS_A)

    first = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))
    first.put(config_a, _checkpoint(str(uuid4())), _metadata(), {})

    restarted = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))
    attacker_config = _config(TENANT_B, ANALYSIS_A)

    with pytest.raises(CheckpointAccessDenied):
        restarted.get_tuple(attacker_config)

    assert saver.get_tuple_calls == []
    assert config_a["configurable"]["thread_id"] in saver.store


def test_resume_unknown_analysis_denied() -> None:
    repo = _repo_with_a()
    saver = DictSaver()
    unknown_config = _config(TENANT_A, uuid4())

    checkpointer = TenantAwareCheckpointer(saver, RepoAuthorizer(repo))

    with pytest.raises(CheckpointAccessDenied):
        checkpointer.get_tuple(unknown_config)

    assert saver.get_tuple_calls == []


def test_repo_authorizer_satisfies_protocol() -> None:
    assert isinstance(RepoAuthorizer(_repo_with_a()), AnalysisAuthorizer)
