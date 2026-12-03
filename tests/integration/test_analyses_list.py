from __future__ import annotations

from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from schemadrift.api import deps
from schemadrift.api.deps import AuthContext, InMemoryAnalysisRepository, require_auth
from schemadrift.api.routers import analyses
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

TENANT_A = UUID("00000000-0000-4000-8000-00000000000a")
TENANT_B = UUID("00000000-0000-4000-8000-00000000000b")
ACTOR = UUID("00000000-0000-4000-8000-00000000000c")
PROJECT = UUID("00000000-0000-4000-8000-00000000000d")
PROFILE = UUID("00000000-0000-4000-8000-00000000000e")


def _run(tenant: UUID, n: int) -> AnalysisRun:
    from datetime import UTC, datetime
    from datetime import timedelta

    run = AnalysisRun(
        tenant_id=tenant,
        id=UUID(int=10_000 + n),
        project_id=PROJECT,
        database_profile_id=PROFILE,
        repository_snapshot_id=None,
        requested_by=ACTOR,
        migration_artifact_ref=f"artifact-{n}.sql",
        migration_sha256=b"\x00" * 32,
        parser_version="1.0.0",
        rule_set_version="1.0.0",
        model_config_version="1.0.0",
        postgres_server_version="18.7",
        thread_id=f"{tenant}:{UUID(int=10_000 + n)}",
        status=AnalysisStatus.COMPLETE,
        created_at=datetime(2026, 12, 3, tzinfo=UTC) + timedelta(days=n),
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={"statements": []},
    )
    return run


def _client(repo: InMemoryAnalysisRepository, tenant: UUID = TENANT_A) -> TestClient:
    app = FastAPI()
    app.include_router(analyses.router)
    app.dependency_overrides[require_auth] = lambda: AuthContext(tenant_id=tenant, actor_id=ACTOR)
    app.dependency_overrides[deps.get_analysis_repo] = lambda: repo
    return TestClient(app)


def test_list_requires_auth() -> None:
    # no dependency override -> require_auth raises -> handled by require_auth itself (401)
    app = FastAPI()
    app.include_router(analyses.router)
    response = TestClient(app).get("/analyses")
    assert response.status_code == 401


def test_list_scoped_to_tenant_and_ordered_desc() -> None:
    repo = InMemoryAnalysisRepository()
    for n in range(3):
        repo.add(_run(TENANT_A, n))
    repo.add(_run(TENANT_B, 99))
    client = _client(repo)
    body = client.get("/analyses").json()
    assert [item["analysis_id"] for item in body["items"]] == [
        str(UUID(int=10_002)),
        str(UUID(int=10_001)),
        str(UUID(int=10_000)),
    ]
    assert body["has_more"] is False


def test_list_limit_and_offset_and_has_more() -> None:
    repo = InMemoryAnalysisRepository()
    for n in range(5):
        repo.add(_run(TENANT_A, n))
    client = _client(repo)
    page1 = client.get("/analyses", params={"limit": 2, "offset": 0}).json()
    assert len(page1["items"]) == 2
    assert page1["has_more"] is True
    page2 = client.get("/analyses", params={"limit": 2, "offset": 4}).json()
    assert len(page2["items"]) == 1
    assert page2["has_more"] is False


def test_list_rejects_out_of_range_limit() -> None:
    repo = InMemoryAnalysisRepository()
    client = _client(repo)
    assert client.get("/analyses", params={"limit": 0}).status_code == 422
    assert client.get("/analyses", params={"limit": 101}).status_code == 422
