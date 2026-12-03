from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from schemadrift.api.deps import InMemoryAnalysisRepository
from schemadrift_core.application.ports.repositories import (
    ACTOR_GUC,
    TENANT_GUC,
    Repository,
    SetConfigStatement,
    TenantContext,
    clear_tenant_context,
    current_tenant_context,
    set_tenant_context,
    tenant_context,
    tenant_context_statements,
)
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus


def test_tenant_context_set_and_clear() -> None:
    context = TenantContext(tenant_id=uuid4(), actor_id=uuid4())
    token = set_tenant_context(context)
    assert current_tenant_context() == context
    clear_tenant_context(token)
    assert current_tenant_context() is None


def test_tenant_context_manager_resets() -> None:
    context = TenantContext(tenant_id=uuid4(), actor_id=uuid4())
    with tenant_context(context) as active:
        assert active == context
        assert current_tenant_context() == context
    assert current_tenant_context() is None


def test_tenant_context_statements_cover_both_gucs() -> None:
    context = TenantContext(tenant_id=uuid4(), actor_id=uuid4())
    statements = tenant_context_statements(context)
    assert [statement.name for statement in statements] == [TENANT_GUC, ACTOR_GUC]
    assert statements[0].params == (str(context.tenant_id),)
    assert statements[1].params == (str(context.actor_id),)


def test_set_config_statement_emits_allowlisted_guc_with_bound_param() -> None:
    value = uuid4()
    statement = SetConfigStatement(TENANT_GUC, value)
    assert statement.name == TENANT_GUC
    assert statement.sql == "SELECT set_config('app.tenant_id', %s, true)"
    assert statement.params == (str(value),)
    assert str(value) not in statement.sql


def test_set_config_statement_local_flag_is_rendered() -> None:
    statement = SetConfigStatement(ACTOR_GUC, uuid4(), is_local=False)
    assert statement.sql == "SELECT set_config('app.actor_id', %s, false)"


def test_set_config_statement_rejects_unapproved_guc() -> None:
    with pytest.raises(ValueError):
        SetConfigStatement("app.unapproved", uuid4())


def test_repository_protocol_has_tenant_scoped_lookup() -> None:
    assert hasattr(Repository, "get_by_tenant_and_id")


def test_repository_protocol_has_no_generic_get_by_id() -> None:
    assert not hasattr(Repository, "get_by_id")


def test_tenant_context_is_hashable_value_object() -> None:
    tenant_id = UUID(int=1)
    actor_id = UUID(int=2)
    assert TenantContext(tenant_id=tenant_id, actor_id=actor_id) == TenantContext(
        tenant_id=tenant_id, actor_id=actor_id
    )


def _make_run(tenant_id: UUID, run_id: UUID) -> AnalysisRun:
    return AnalysisRun(
        tenant_id=tenant_id,
        id=run_id,
        project_id=uuid4(),
        database_profile_id=uuid4(),
        repository_snapshot_id=None,
        requested_by=uuid4(),
        migration_artifact_ref="artifact://migration/1",
        migration_sha256=b"\x00" * 32,
        parser_version="pg-parser-1.0",
        rule_set_version="rules-2.1",
        model_config_version="model-cfg-3",
        postgres_server_version="18.7",
        thread_id=f"{tenant_id}:{run_id}",
        status=AnalysisStatus.QUEUED,
        created_at=datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={},
    )


class _FourMethodFake:
    def get_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> AnalysisRun | None:
        return None

    def list_by_tenant(self, tenant_id: UUID, *, limit: int | None = None) -> Sequence[AnalysisRun]:
        return []

    def update_by_tenant_and_id(
        self, tenant_id: UUID, id: UUID, **changes: object
    ) -> AnalysisRun | None:
        return None

    def delete_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> bool:
        return False


def test_repository_protocol_methods_are_all_tenant_scoped() -> None:
    attrs = Repository.__protocol_attrs__
    assert attrs == {
        "get_by_tenant_and_id",
        "list_by_tenant",
        "update_by_tenant_and_id",
        "delete_by_tenant_and_id",
    }
    assert all("tenant" in name for name in attrs)


def test_repository_protocol_has_no_generic_get_by_id_or_list() -> None:
    assert not hasattr(Repository, "get_by_id")
    assert not hasattr(Repository, "list")


def test_four_method_fake_satisfies_repository_protocol() -> None:
    assert isinstance(_FourMethodFake(), Repository)


def test_in_memory_list_by_tenant_is_tenant_scoped() -> None:
    repo = InMemoryAnalysisRepository()
    tenant_a = uuid4()
    tenant_b = uuid4()
    run_a = _make_run(tenant_a, uuid4())
    run_b = _make_run(tenant_b, uuid4())
    repo.add(run_a)
    repo.add(run_b)
    assert list(repo.list_by_tenant(tenant_a)) == [run_a]
    assert list(repo.list_by_tenant(tenant_b)) == [run_b]
    assert list(repo.list_by_tenant(tenant_a, limit=0)) == []


def test_in_memory_update_and_delete_are_tenant_scoped_no_op_across_tenants() -> None:
    repo = InMemoryAnalysisRepository()
    tenant_a = uuid4()
    tenant_b = uuid4()
    run = _make_run(tenant_a, uuid4())
    repo.add(run)
    assert repo.update_by_tenant_and_id(tenant_b, run.id, status=AnalysisStatus.FAILED) is None
    assert repo.get_by_tenant_and_id(tenant_a, run.id) == run
    assert repo.delete_by_tenant_and_id(tenant_b, run.id) is False
    assert repo.get_by_tenant_and_id(tenant_a, run.id) == run
    updated = repo.update_by_tenant_and_id(tenant_a, run.id, status=AnalysisStatus.FAILED)
    assert updated is not None
    assert updated.status == AnalysisStatus.FAILED
    assert repo.delete_by_tenant_and_id(tenant_a, run.id) is True
    assert repo.get_by_tenant_and_id(tenant_a, run.id) is None
