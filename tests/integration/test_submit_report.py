from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from schemadrift.api import deps
from schemadrift.api.deps import (
    AuthContext,
    InMemoryAnalysisRepository,
    InMemoryEvidenceRepository,
    InMemoryFindingRepository,
    require_auth,
)
from schemadrift.api.errors import not_found
from schemadrift.api.routers import analyses, events
from schemadrift_core.application.ports.object_store import ObjectRef
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

TENANT_A = uuid4()
ACTOR_A = uuid4()
TENANT_B = uuid4()
ACTOR_B = uuid4()
PROJECT = uuid4()
PROFILE = uuid4()
SNAPSHOT = uuid4()

_MIGRATION = b"ALTER TABLE users DROP COLUMN legacy;\n"


class FakeObjectStore:
    def __init__(self) -> None:
        self.puts: list[dict[str, object]] = []
        self._objects: dict[tuple[str, str], bytes] = {}

    def put_object(
        self,
        tenant_id: str,
        artifact_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> ObjectRef:
        self.puts.append(
            {
                "tenant_id": tenant_id,
                "artifact_key": artifact_key,
                "data": data,
                "content_type": content_type,
            }
        )
        self._objects[(tenant_id, artifact_key)] = data
        return ObjectRef(tenant_id=tenant_id, artifact_key=artifact_key)

    def get_object(self, ref: ObjectRef) -> bytes:
        return self._objects[(ref.tenant_id, ref.artifact_key)]

    def delete_object(self, ref: ObjectRef) -> None:
        return None

    def signed_url(self, ref: ObjectRef, *, expires_seconds: int = 300) -> str:
        return ""


class SimulatingUnitOfWork:
    def __init__(self, repo: InMemoryAnalysisRepository) -> None:
        self._repo = repo
        self._context: deps.TenantContext | None = None
        self.commits = 0
        self.rollbacks = 0

    def set_tenant_context(self, context: deps.TenantContext) -> None:
        self._context = context

    def clear_tenant_context(self) -> None:
        self._context = None

    async def commit(self) -> None:
        self.commits += 1
        now = datetime.now(UTC)
        for key, run in list(self._repo.rows.items()):
            if key[0] == self._context.tenant_id and run.status is AnalysisStatus.QUEUED:  # type: ignore[union-attr]
                self._repo.rows[key] = dataclasses.replace(
                    run,
                    status=AnalysisStatus.COMPLETE,
                    started_at=now,
                    completed_at=now,
                )

    async def rollback(self) -> None:
        self.rollbacks += 1


def _build_app(
    store: FakeObjectStore,
    repo: InMemoryAnalysisRepository,
    uow: SimulatingUnitOfWork,
    auth: AuthContext,
    findings_repo: InMemoryFindingRepository,
    evidence_repo: InMemoryEvidenceRepository,
) -> FastAPI:
    app = FastAPI()
    app.include_router(analyses.router)
    app.include_router(events.router)
    app.dependency_overrides[require_auth] = lambda: auth
    app.dependency_overrides[deps.get_object_store] = lambda: store
    app.dependency_overrides[deps.get_analysis_repo] = lambda: repo
    app.dependency_overrides[deps.get_uow] = lambda: uow
    app.dependency_overrides[deps.get_finding_repo] = lambda: findings_repo
    app.dependency_overrides[deps.get_evidence_repo] = lambda: evidence_repo
    app.dependency_overrides[deps.get_parser] = lambda: deps.DefaultParser()
    app.dependency_overrides[deps.get_reference_directory] = lambda: deps.ReferenceDirectory(
        profile_ids={PROFILE},
        snapshot_ids={SNAPSHOT},
        profile_revisions={PROFILE: 3},
        snapshot_commits={SNAPSHOT: "a" * 40},
    )
    return app


def _harness(
    auth: AuthContext | None = None,
) -> tuple[TestClient, FakeObjectStore, InMemoryAnalysisRepository]:
    store = FakeObjectStore()
    repo = InMemoryAnalysisRepository()
    uow = SimulatingUnitOfWork(repo)
    findings_repo = InMemoryFindingRepository()
    evidence_repo = InMemoryEvidenceRepository()
    app = _build_app(
        store, repo, uow, auth or AuthContext(TENANT_A, ACTOR_A), findings_repo, evidence_repo
    )
    return TestClient(app), store, repo


def _submit(
    client: TestClient, *, data: bytes = _MIGRATION, filename: str = "migration.sql"
) -> Any:
    return client.post(
        "/analyses",
        files={"migration": (filename, data, "application/sql")},
        data={
            "project_id": str(PROJECT),
            "database_profile_id": str(PROFILE),
            "repository_snapshot_id": str(SNAPSHOT),
        },
    )


def test_submit_then_report_is_complete_with_finding() -> None:
    client, store, _ = _harness()

    created = _submit(client)
    assert created.status_code == 200
    body = created.json()
    assert body["status"] == "complete"
    analysis_id = body["analysis_id"]
    assert len(store.puts) == 1

    fetched = client.get(f"/analyses/{analysis_id}")
    assert fetched.status_code == 200
    report_body = fetched.json()
    assert report_body["status"] == "complete"
    report = report_body["report"]
    assert report is not None
    assert len(report["findings"]) >= 1
    for finding in report["findings"]:
        assert finding["evidence_ids"] or finding["status"] == "unknown"


def test_cross_tenant_get_is_non_enumerating_404() -> None:
    client, _, _ = _harness()
    analysis_id = _submit(client).json()["analysis_id"]

    attacker, _, _ = _harness(AuthContext(TENANT_B, ACTOR_B))
    # Share the same repo so the run exists but is owned by tenant A.
    attacker.app.dependency_overrides[deps.get_analysis_repo] = lambda: (
        client.app.dependency_overrides[deps.get_analysis_repo]()
    )

    denied = attacker.get(f"/analyses/{analysis_id}")
    missing = attacker.get(f"/analyses/{uuid4()}")

    assert denied.status_code == 404
    assert missing.status_code == 404
    assert denied.json() == missing.json() == not_found().detail


def test_oversize_upload_is_422_without_store_put() -> None:
    client, store, _ = _harness()
    response = _submit(client, data=b"x" * 1_048_577)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert store.puts == []


def test_binary_upload_is_422_without_store_put() -> None:
    client, store, _ = _harness()
    response = _submit(client, data=b"SELECT \x00 1;")
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert store.puts == []


def test_unknown_profile_is_non_enumerating_404() -> None:
    client, store, _ = _harness()
    response = client.post(
        "/analyses",
        files={"migration": ("migration.sql", _MIGRATION, "application/sql")},
        data={
            "project_id": str(PROJECT),
            "database_profile_id": str(uuid4()),
            "repository_snapshot_id": str(SNAPSHOT),
        },
    )
    assert response.status_code == 404
    assert response.json() == not_found().detail
    assert store.puts == []


def test_created_run_is_immutable_and_tenant_scoped() -> None:
    client, _, repo = _harness()
    analysis_id = UUID(_submit(client).json()["analysis_id"])
    run = repo.get_by_tenant_and_id(TENANT_A, analysis_id)
    assert run is not None
    assert run.tenant_id == TENANT_A
    assert run.thread_id == f"{TENANT_A}:{analysis_id}"
    assert repo.get_by_tenant_and_id(TENANT_B, analysis_id) is None


def test_analysis_run_type_is_domain_analysis_run() -> None:
    client, _, repo = _harness()
    analysis_id = UUID(_submit(client).json()["analysis_id"])
    assert isinstance(repo.get_by_tenant_and_id(TENANT_A, analysis_id), AnalysisRun)


def test_created_run_binds_version_metadata() -> None:
    client, _, repo = _harness()
    analysis_id = UUID(_submit(client).json()["analysis_id"])

    run = repo.get_by_tenant_and_id(TENANT_A, analysis_id)
    assert run is not None
    assert run.runbook_index_version == "1.0.0"
    assert run.database_profile_revision == 3
    assert run.source_commit == "a" * 40


def test_unsupported_sql_is_reported_incomplete_not_safe() -> None:
    client, _, _ = _harness()

    created = _submit(client, data=b"SELECT 1;\n")
    assert created.status_code == 200
    analysis_id = created.json()["analysis_id"]

    fetched = client.get(f"/analyses/{analysis_id}")
    report = fetched.json()["report"]
    assert report is not None
    assert report["status"] == "partial"
    rule_ids = {finding["rule_id"] for finding in report["findings"]}
    assert "PARSE_UNSUPPORTED" in rule_ids
    assert "NO_DESTRUCTIVE_CHANGE" not in rule_ids
    incomplete = next(f for f in report["findings"] if f["rule_id"] == "PARSE_UNSUPPORTED")
    assert incomplete["status"] == "unknown"
    assert any("must not be treated as safe" in note for note in report["limitations"])
