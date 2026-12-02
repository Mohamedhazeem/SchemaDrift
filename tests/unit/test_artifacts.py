import dataclasses
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from schemadrift.application.artifacts import persist_migration
from schemadrift_core.application.ports.object_store import DEFAULT_URL_TTL_SECONDS, ObjectRef
from schemadrift_core.application.ports.repositories import TenantContext
from schemadrift_core.domain.analysis import (
    AnalysisRun,
    AnalysisStatus,
    ArtifactKind,
    RedactionState,
)

_CONTENT = b"CREATE TABLE widget (id integer PRIMARY KEY);\n"
_SHA256 = b"\x11" * 32


@dataclasses.dataclass
class FakeUpload:
    content: bytes
    sha256: bytes
    size: int
    filename: str = "migration.sql"


class FakeObjectStore:
    def __init__(self) -> None:
        self.puts: list[dict[str, object]] = []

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
        return ObjectRef(tenant_id=tenant_id, artifact_key=artifact_key)

    def get_object(self, ref: ObjectRef) -> bytes:
        return b""

    def delete_object(self, ref: ObjectRef) -> None:
        return None

    def signed_url(self, ref: ObjectRef, *, expires_seconds: int = DEFAULT_URL_TTL_SECONDS) -> str:
        return ""


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.contexts: list[TenantContext] = []
        self.commits = 0
        self.rollbacks = 0

    def set_tenant_context(self, context: TenantContext) -> None:
        self.contexts.append(context)

    def clear_tenant_context(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


def _make_run() -> AnalysisRun:
    tenant_id = uuid4()
    analysis_id = uuid4()
    return AnalysisRun(
        tenant_id=tenant_id,
        id=analysis_id,
        project_id=uuid4(),
        database_profile_id=uuid4(),
        repository_snapshot_id=uuid4(),
        requested_by=uuid4(),
        migration_artifact_ref="artifact://migration/1",
        migration_sha256=_SHA256,
        parser_version="pg-parser-1.0",
        rule_set_version="rules-2.1",
        model_config_version="model-cfg-3",
        postgres_server_version="18.7",
        thread_id=f"{tenant_id}:{analysis_id}",
        status=AnalysisStatus.QUEUED,
        created_at=datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={},
    )


def _make_ctx(run: AnalysisRun) -> TenantContext:
    return TenantContext(tenant_id=run.tenant_id, actor_id=run.requested_by)


def _make_upload(filename: str = "migration.sql") -> FakeUpload:
    return FakeUpload(content=_CONTENT, sha256=_SHA256, size=len(_CONTENT), filename=filename)


def test_put_object_receives_tenant_scoped_key_and_content() -> None:
    run = _make_run()
    store = FakeObjectStore()
    upload = _make_upload()

    persist_migration(FakeUnitOfWork(), store, _make_ctx(run), run, upload)

    assert len(store.puts) == 1
    put = store.puts[0]
    assert put["tenant_id"] == str(run.tenant_id)
    assert put["artifact_key"] == f"{run.id}/migration.sql"
    assert put["data"] == _CONTENT
    assert put["content_type"] == "application/sql"


def test_returned_artifact_fields_are_correct() -> None:
    run = _make_run()
    store = FakeObjectStore()

    artifact = persist_migration(FakeUnitOfWork(), store, _make_ctx(run), run, _make_upload())

    assert artifact.artifact_kind is ArtifactKind.MIGRATION_SQL
    assert artifact.sha256 == _SHA256
    assert artifact.byte_size == len(_CONTENT)
    assert artifact.tenant_id == run.tenant_id
    assert artifact.analysis_id == run.id
    assert artifact.object_ref == f"{run.id}/migration.sql"
    assert artifact.content_type == "application/sql"
    assert artifact.redaction_state is RedactionState.NOT_REQUIRED
    assert artifact.created_at.tzinfo is not None
    assert artifact.created_at.utcoffset() == UTC.utcoffset(artifact.created_at)


def test_filename_is_never_used_as_path() -> None:
    run = _make_run()
    store = FakeObjectStore()
    malicious = "../../etc/passwd.sql"
    upload = _make_upload(filename=malicious)

    persist_migration(FakeUnitOfWork(), store, _make_ctx(run), run, upload)

    key = store.puts[0]["artifact_key"]
    assert key == f"{run.id}/migration.sql"
    assert malicious not in str(key)
    assert ".." not in str(key)


def test_tenant_context_mismatch_is_rejected() -> None:
    run = _make_run()
    store = FakeObjectStore()
    other = TenantContext(tenant_id=uuid4(), actor_id=run.requested_by)

    with pytest.raises(ValueError):
        persist_migration(FakeUnitOfWork(), store, other, run, _make_upload())

    assert store.puts == []
