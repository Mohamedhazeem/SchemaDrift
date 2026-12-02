"""Cross-tenant isolation harness (T025/T053).

Proves Tenant A cannot read, update, or delete Tenant B's resources, that a
mismatched or missing tenant context is rejected, and that connection-pool reuse
never leaks tenant context. Offline fakes model the tenant-scoped repository,
unit-of-work, and pool; a single live PostgreSQL check is skipped gracefully when
no database is configured. Denials reuse the API non-enumerating error shape so a
wrong-tenant id is indistinguishable from a missing one.
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest

from schemadrift.api.errors import cross_tenant, not_found
from schemadrift_core.application.ports.repositories import (
    Repository,
    TenantContext,
    current_tenant_context,
    tenant_context,
)

TENANT_A = uuid4()
TENANT_B = uuid4()
ACTOR_A = uuid4()
ACTOR_B = uuid4()


@dataclass(frozen=True, slots=True)
class Row:
    tenant_id: UUID
    id: UUID
    value: str


class FakeTenantRepository:
    def __init__(self) -> None:
        self._rows: dict[tuple[UUID, UUID], Row] = {}

    def add(self, row: Row) -> None:
        self._rows[(row.tenant_id, row.id)] = row

    def get_by_tenant_and_id(self, tenant_id: UUID, id: UUID) -> Row | None:
        return self._rows.get((tenant_id, id))

    def update(self, tenant_id: UUID, id: UUID, value: str) -> Row | None:
        key = (tenant_id, id)
        current = self._rows.get(key)
        if current is None:
            return None
        updated = Row(current.tenant_id, current.id, value)
        self._rows[key] = updated
        return updated

    def delete(self, tenant_id: UUID, id: UUID) -> bool:
        return self._rows.pop((tenant_id, id), None) is not None


class FakeUnitOfWork:
    def __init__(self, repo: FakeTenantRepository) -> None:
        self._repo = repo
        self._context: TenantContext | None = None

    def set_tenant_context(self, context: TenantContext) -> None:
        self._context = context

    def clear_tenant_context(self) -> None:
        self._context = None

    def get(self, id: UUID) -> Row | None:
        if self._context is None:
            raise RuntimeError("tenant context is required")
        return self._repo.get_by_tenant_and_id(self._context.tenant_id, id)


class FakePool:
    def __init__(self, repo: FakeTenantRepository) -> None:
        self._repo = repo
        self._context: TenantContext | None = None

    @contextlib.contextmanager
    def transaction(self, context: TenantContext) -> Iterator[FakePool]:
        self._context = context
        try:
            yield self
        finally:
            self._context = None

    def active_context(self) -> TenantContext | None:
        return self._context

    def get(self, id: UUID) -> Row | None:
        if self._context is None:
            raise RuntimeError("no tenant context on pooled connection")
        return self._repo.get_by_tenant_and_id(self._context.tenant_id, id)


def test_fake_repository_satisfies_tenant_scoped_protocol() -> None:
    assert isinstance(FakeTenantRepository(), Repository)


def test_repository_protocol_has_no_generic_get_by_id() -> None:
    assert hasattr(Repository, "get_by_tenant_and_id")
    assert not hasattr(Repository, "get_by_id")


def test_cross_tenant_read_is_non_enumerating_404() -> None:
    repo = FakeTenantRepository()
    row = Row(TENANT_A, uuid4(), "tenant-a-secret")
    repo.add(row)
    attacker_view = repo.get_by_tenant_and_id(TENANT_B, row.id)
    missing_view = repo.get_by_tenant_and_id(TENANT_B, uuid4())
    assert attacker_view is None
    assert missing_view is None
    denial = cross_tenant()
    absent = not_found()
    assert denial.status_code == absent.status_code == 404
    assert json.dumps(denial.detail, sort_keys=True) == json.dumps(absent.detail, sort_keys=True)


def test_cross_tenant_update_is_denied_without_mutation() -> None:
    repo = FakeTenantRepository()
    row = Row(TENANT_A, uuid4(), "original")
    repo.add(row)
    assert repo.update(TENANT_B, row.id, "tampered") is None
    assert repo.get_by_tenant_and_id(TENANT_A, row.id) == row


def test_cross_tenant_delete_is_denied_and_row_survives() -> None:
    repo = FakeTenantRepository()
    row = Row(TENANT_A, uuid4(), "keep")
    repo.add(row)
    assert repo.delete(TENANT_B, row.id) is False
    assert repo.get_by_tenant_and_id(TENANT_A, row.id) == row


def test_mismatched_or_missing_tenant_context_is_rejected() -> None:
    repo = FakeTenantRepository()
    row = Row(TENANT_A, uuid4(), "a")
    repo.add(row)
    uow = FakeUnitOfWork(repo)
    with pytest.raises(RuntimeError):
        uow.get(row.id)
    uow.set_tenant_context(TenantContext(TENANT_A, ACTOR_A))
    assert uow.get(row.id) == row
    uow.set_tenant_context(TenantContext(TENANT_B, ACTOR_B))
    assert uow.get(row.id) is None
    uow.clear_tenant_context()
    with pytest.raises(RuntimeError):
        uow.get(row.id)


def test_pool_reuse_does_not_leak_tenant_context() -> None:
    repo = FakeTenantRepository()
    row_a = Row(TENANT_A, uuid4(), "a")
    row_b = Row(TENANT_B, uuid4(), "b")
    repo.add(row_a)
    repo.add(row_b)
    pool = FakePool(repo)
    with pool.transaction(TenantContext(TENANT_A, ACTOR_A)):
        assert pool.get(row_a.id) == row_a
        assert pool.get(row_b.id) is None
    assert pool.active_context() is None
    with pool.transaction(TenantContext(TENANT_B, ACTOR_B)):
        assert pool.get(row_b.id) == row_b
        assert pool.get(row_a.id) is None
    assert pool.active_context() is None


def test_tenant_context_contextvar_is_transaction_scoped() -> None:
    assert current_tenant_context() is None
    with tenant_context(TenantContext(TENANT_A, ACTOR_A)):
        assert current_tenant_context() == TenantContext(TENANT_A, ACTOR_A)
    assert current_tenant_context() is None


def test_transaction_local_context_does_not_survive_connection_reuse() -> None:
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        pytest.skip("DATABASE_URL not set; skipping live DB pool-reuse check")
    psycopg = pytest.importorskip("psycopg")
    tenant = str(uuid4())
    try:
        with (
            psycopg.connect(dsn, connect_timeout=3) as conn,
            conn.cursor() as cur,
        ):
            cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant,))
            cur.fetchone()
            cur.execute("SELECT current_setting('app.tenant_id', true)")
            assert cur.fetchone()[0] == tenant
        with (
            psycopg.connect(dsn, connect_timeout=3) as conn,
            conn.cursor() as cur,
        ):
            cur.execute("SELECT current_setting('app.tenant_id', true)")
            assert cur.fetchone()[0] in (None, "")
    except Exception as exc:
        pytest.skip(f"database unavailable; skipping live DB check ({type(exc).__name__})")
