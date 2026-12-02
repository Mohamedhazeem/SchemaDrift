from uuid import UUID, uuid4

import pytest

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
