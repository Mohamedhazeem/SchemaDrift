from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from schemadrift_core.domain.analysis import (
    AnalysisArtifact,
    AnalysisRun,
    AnalysisStatus,
    ArtifactKind,
    RedactionState,
)

_CREATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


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
        migration_sha256=b"\x00" * 32,
        parser_version="pg-parser-1.0",
        rule_set_version="rules-2.1",
        model_config_version="model-cfg-3",
        postgres_server_version="18.7",
        thread_id=f"{tenant_id}:{analysis_id}",
        status=AnalysisStatus.QUEUED,
        created_at=_CREATED_AT,
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={},
    )


def _make_artifact() -> AnalysisArtifact:
    return AnalysisArtifact(
        tenant_id=uuid4(),
        id=uuid4(),
        analysis_id=uuid4(),
        artifact_kind=ArtifactKind.MIGRATION_SQL,
        object_ref="s3://bucket/key",
        sha256=b"\x00" * 32,
        byte_size=128,
        content_type="application/sql",
        redaction_state=RedactionState.NOT_REQUIRED,
        created_at=_CREATED_AT,
    )


def test_analysis_run_valid_construction() -> None:
    run = _make_run()
    assert run.status is AnalysisStatus.QUEUED
    assert run.thread_id == f"{run.tenant_id}:{run.id}"
    assert run.repository_snapshot_id is not None
    assert run.postgres_server_version == "18.7"
    assert run.started_at is None
    assert run.completed_at is None
    assert run.error_code is None
    assert run.coverage == {}


def test_analysis_run_optional_fields_accept_none() -> None:
    run = replace(_make_run(), repository_snapshot_id=None, postgres_server_version=None)
    assert run.repository_snapshot_id is None
    assert run.postgres_server_version is None


def test_analysis_run_version_binding_defaults_to_none() -> None:
    run = _make_run()
    assert run.runbook_index_version is None
    assert run.database_profile_revision is None
    assert run.source_commit is None


def test_analysis_run_version_binding_accepts_values() -> None:
    run = replace(
        _make_run(),
        runbook_index_version="1.0.0",
        database_profile_revision=3,
        source_commit="a" * 40,
    )
    assert run.runbook_index_version == "1.0.0"
    assert run.database_profile_revision == 3
    assert run.source_commit == "a" * 40


def test_thread_id_mismatch_raises() -> None:
    run = _make_run()
    with pytest.raises(ValueError):
        replace(run, thread_id="not-the-right-thread")


def test_created_at_must_be_utc() -> None:
    run = _make_run()
    naive = datetime(2026, 12, 2, 12, 0)
    with pytest.raises(ValueError):
        replace(run, created_at=naive)


def test_started_at_must_be_utc() -> None:
    run = _make_run()
    naive = datetime(2026, 12, 2, 12, 0)
    with pytest.raises(ValueError):
        replace(run, started_at=naive)


def test_completed_at_rejects_non_utc_offset() -> None:
    run = _make_run()
    offset = timezone(timedelta(hours=2))
    with pytest.raises(ValueError):
        replace(run, completed_at=datetime(2026, 12, 2, 12, 0, tzinfo=offset))


def test_negative_byte_size_raises() -> None:
    artifact = _make_artifact()
    with pytest.raises(ValueError):
        replace(artifact, byte_size=-1)


def test_zero_byte_size_is_allowed() -> None:
    artifact = replace(_make_artifact(), byte_size=0)
    assert artifact.byte_size == 0


def test_analysis_status_membership_enforced() -> None:
    assert AnalysisStatus("complete") is AnalysisStatus.COMPLETE
    with pytest.raises(ValueError):
        AnalysisStatus("bogus")


def test_artifact_kind_membership_enforced() -> None:
    assert ArtifactKind("report_json") is ArtifactKind.REPORT_JSON
    with pytest.raises(ValueError):
        ArtifactKind("bogus")


def test_redaction_state_membership_enforced() -> None:
    assert RedactionState("redacted") is RedactionState.REDACTED
    with pytest.raises(ValueError):
        RedactionState("bogus")


def test_analysis_status_value_set_matches_migration() -> None:
    assert {member.value for member in AnalysisStatus} == {
        "queued",
        "running",
        "partial",
        "complete",
        "awaiting_approval",
        "failed",
        "cancelled",
    }


def test_artifact_kind_value_set_matches_migration() -> None:
    assert {member.value for member in ArtifactKind} == {
        "migration_sql",
        "repo_manifest",
        "report_json",
        "sandbox_log",
        "plan_json",
    }


def test_redaction_state_value_set_matches_migration() -> None:
    assert {member.value for member in RedactionState} == {
        "not_required",
        "redacted",
        "blocked",
        "unknown",
    }


def test_analysis_run_is_immutable() -> None:
    run = _make_run()
    with pytest.raises(FrozenInstanceError):
        run.status = AnalysisStatus.COMPLETE  # type: ignore[misc]


def test_analysis_artifact_is_immutable() -> None:
    artifact = _make_artifact()
    with pytest.raises(FrozenInstanceError):
        artifact.byte_size = 1  # type: ignore[misc]
