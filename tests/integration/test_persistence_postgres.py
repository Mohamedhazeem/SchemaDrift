from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL not set; skipping Postgres persistence tests",
)

TENANT = UUID("00000000-0000-4000-8000-000000000001")
ACTOR = UUID("00000000-0000-4000-8000-000000000002")
PROJECT = UUID("00000000-0000-4000-8000-000000000003")
PROFILE = UUID("00000000-0000-4000-8000-000000000004")


def _run() -> AnalysisRun:
    run_id = uuid4()
    return AnalysisRun(
        tenant_id=TENANT,
        id=run_id,
        project_id=PROJECT,
        database_profile_id=PROFILE,
        repository_snapshot_id=None,
        requested_by=ACTOR,
        migration_artifact_ref=f"{run_id}/migration.sql",
        migration_sha256=b"\x00" * 32,
        parser_version="1.0.0",
        rule_set_version="1.0.0",
        model_config_version="1.0.0",
        postgres_server_version="18.7",
        thread_id=f"{TENANT}:{run_id}",
        status=AnalysisStatus.COMPLETE,
        created_at=datetime.now(UTC),
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={"statements": []},
    )


def test_postgres_roundtrip() -> None:
    from schemadrift.infrastructure.persistence import (
        DatabaseSession,
        PostgresAnalysisRepository,
        get_pool,
    )

    pool = get_pool(os.environ["TEST_DATABASE_URL"])
    session = DatabaseSession(pool)
    try:
        session.set_tenant(TENANT, ACTOR)
        repo = PostgresAnalysisRepository(session)
        run = _run()
        repo.add(run)
        fetched = repo.get_by_tenant_and_id(TENANT, run.id)
        assert fetched is not None
        assert fetched.migration_artifact_ref == run.migration_artifact_ref
        assert fetched.status is AnalysisStatus.COMPLETE
        listed = repo.list_by_tenant(TENANT, limit=5)
        assert any(item.id == run.id for item in listed)
        assert repo.delete_by_tenant_and_id(TENANT, run.id) is True
        assert repo.get_by_tenant_and_id(TENANT, run.id) is None
    finally:
        session.close()
