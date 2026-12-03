from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from schemadrift.api import deps
from schemadrift.api.deps import AuthContext, InMemoryAnalysisRepository, require_auth
from schemadrift.api.errors import not_found
from schemadrift.api.routers import events
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

TENANT_A = uuid4()
ACTOR_A = uuid4()
TENANT_B = uuid4()
ACTOR_B = uuid4()


def _run(tenant_id: UUID, analysis_id: UUID, status: AnalysisStatus) -> AnalysisRun:
    now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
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
        thread_id=f"{tenant_id}:{analysis_id}",
        status=status,
        created_at=now,
        started_at=now,
        completed_at=now if status in _TERMINAL else None,
        error_code=None,
        coverage={},
    )


_TERMINAL = frozenset(
    {
        AnalysisStatus.COMPLETE,
        AnalysisStatus.PARTIAL,
        AnalysisStatus.FAILED,
        AnalysisStatus.CANCELLED,
    }
)


def _app(repo: InMemoryAnalysisRepository, auth: AuthContext) -> FastAPI:
    app = FastAPI()
    app.include_router(events.router)
    app.dependency_overrides[require_auth] = lambda: auth
    app.dependency_overrides[deps.get_analysis_repo] = lambda: repo
    return app


def test_authorized_stream_yields_progress_then_terminal() -> None:
    repo = InMemoryAnalysisRepository()
    analysis_id = uuid4()
    repo.add(_run(TENANT_A, analysis_id, AnalysisStatus.COMPLETE))
    client = TestClient(_app(repo, AuthContext(TENANT_A, ACTOR_A)))

    response = client.get(f"/analyses/{analysis_id}/events")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: progress" in body
    assert "event: terminal" in body
    assert '"status": "complete"' in body
    assert body.index("event: progress") < body.index("event: terminal")


def test_running_stream_still_terminates() -> None:
    repo = InMemoryAnalysisRepository()
    analysis_id = uuid4()
    repo.add(_run(TENANT_A, analysis_id, AnalysisStatus.RUNNING))
    client = TestClient(_app(repo, AuthContext(TENANT_A, ACTOR_A)))

    response = client.get(f"/analyses/{analysis_id}/events")

    assert response.status_code == 200
    assert "event: progress" in response.text
    assert "event: terminal" in response.text


def test_cross_tenant_stream_is_404_before_any_event() -> None:
    repo = InMemoryAnalysisRepository()
    analysis_id = uuid4()
    repo.add(_run(TENANT_A, analysis_id, AnalysisStatus.COMPLETE))
    attacker = TestClient(_app(repo, AuthContext(TENANT_B, ACTOR_B)))

    denied = attacker.get(f"/analyses/{analysis_id}/events")
    missing = attacker.get(f"/analyses/{uuid4()}/events")

    assert denied.status_code == 404
    assert missing.status_code == 404
    assert "event:" not in denied.text
    assert denied.json() == missing.json() == not_found().detail
