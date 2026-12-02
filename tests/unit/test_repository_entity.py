from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from schemadrift_core.domain.repository import (
    IngestStatus,
    MatchEngine,
    RepoRedactionState,
    RepositoryObject,
    RepositoryProvider,
    RepositoryReference,
    SymbolKind,
)

_CREATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def _make_object() -> RepositoryObject:
    return RepositoryObject(
        tenant_id=uuid4(),
        id=uuid4(),
        repository_snapshot_id=uuid4(),
        repository_file_id=uuid4(),
        symbol_kind=SymbolKind.COLUMN,
        schema_name="public",
        relation_name="accounts",
        column_name="email",
        normalized_symbol="public.accounts.email",
        line_start=10,
        line_end=12,
        match_engine=MatchEngine.EXACT_SYMBOL,
        content_hash=b"\x00" * 32,
        created_at=_CREATED_AT,
    )


def _make_reference() -> RepositoryReference:
    return RepositoryReference(
        tenant_id=uuid4(),
        id=uuid4(),
        analysis_id=uuid4(),
        repository_object_id=uuid4(),
        repository_snapshot_id=uuid4(),
        commit_sha="a" * 40,
        path="src/app/models.py",
        line_start=10,
        line_end=12,
        match_type=MatchEngine.AST_DERIVED,
        snippet_hash=b"\x11" * 32,
        created_at=_CREATED_AT,
    )


def test_repository_object_valid_construction() -> None:
    obj = _make_object()
    assert obj.symbol_kind is SymbolKind.COLUMN
    assert obj.match_engine is MatchEngine.EXACT_SYMBOL
    assert obj.schema_name == "public"
    assert obj.relation_name == "accounts"
    assert obj.column_name == "email"
    assert obj.normalized_symbol == "public.accounts.email"
    assert obj.line_start == 10
    assert obj.line_end == 12
    assert obj.content_hash == b"\x00" * 32


def test_repository_object_optional_fields_accept_none() -> None:
    obj = replace(_make_object(), schema_name=None, relation_name=None, column_name=None)
    assert obj.schema_name is None
    assert obj.relation_name is None
    assert obj.column_name is None


def test_repository_object_created_at_must_be_utc() -> None:
    obj = _make_object()
    naive = datetime(2026, 12, 2, 12, 0)
    with pytest.raises(ValueError):
        replace(obj, created_at=naive)


def test_repository_object_created_at_rejects_non_utc_offset() -> None:
    obj = _make_object()
    offset = timezone(timedelta(hours=2))
    with pytest.raises(ValueError):
        replace(obj, created_at=datetime(2026, 12, 2, 12, 0, tzinfo=offset))


def test_repository_object_zero_line_start_raises() -> None:
    obj = _make_object()
    with pytest.raises(ValueError):
        replace(obj, line_start=0, line_end=0)


def test_repository_object_negative_line_start_raises() -> None:
    obj = _make_object()
    with pytest.raises(ValueError):
        replace(obj, line_start=-1, line_end=3)


def test_repository_object_line_end_before_start_raises() -> None:
    obj = _make_object()
    with pytest.raises(ValueError):
        replace(obj, line_start=10, line_end=9)


def test_repository_object_empty_normalized_symbol_raises() -> None:
    obj = _make_object()
    with pytest.raises(ValueError):
        replace(obj, normalized_symbol="")


def test_repository_object_empty_content_hash_raises() -> None:
    obj = _make_object()
    with pytest.raises(ValueError):
        replace(obj, content_hash=b"")


def test_repository_object_is_immutable() -> None:
    obj = _make_object()
    with pytest.raises(FrozenInstanceError):
        obj.line_start = 1  # type: ignore[misc]


def test_repository_reference_valid_construction() -> None:
    ref = _make_reference()
    assert ref.commit_sha == "a" * 40
    assert ref.path == "src/app/models.py"
    assert ref.line_start == 10
    assert ref.line_end == 12
    assert ref.match_type is MatchEngine.AST_DERIVED
    assert ref.snippet_hash == b"\x11" * 32


def test_repository_reference_created_at_must_be_utc() -> None:
    ref = _make_reference()
    naive = datetime(2026, 12, 2, 12, 0)
    with pytest.raises(ValueError):
        replace(ref, created_at=naive)


def test_repository_reference_rejects_absolute_path() -> None:
    ref = _make_reference()
    with pytest.raises(ValueError):
        replace(ref, path="/etc/passwd")


def test_repository_reference_rejects_parent_segment() -> None:
    ref = _make_reference()
    with pytest.raises(ValueError):
        replace(ref, path="src/../secrets.py")


def test_repository_reference_zero_line_start_raises() -> None:
    ref = _make_reference()
    with pytest.raises(ValueError):
        replace(ref, line_start=0, line_end=0)


def test_repository_reference_line_end_before_start_raises() -> None:
    ref = _make_reference()
    with pytest.raises(ValueError):
        replace(ref, line_start=10, line_end=9)


def test_repository_reference_empty_commit_sha_raises() -> None:
    ref = _make_reference()
    with pytest.raises(ValueError):
        replace(ref, commit_sha="")


def test_repository_reference_empty_snippet_hash_raises() -> None:
    ref = _make_reference()
    with pytest.raises(ValueError):
        replace(ref, snippet_hash=b"")


def test_repository_reference_is_immutable() -> None:
    ref = _make_reference()
    with pytest.raises(FrozenInstanceError):
        ref.commit_sha = "b" * 40  # type: ignore[misc]


def test_repository_provider_membership_enforced() -> None:
    assert RepositoryProvider("github_app") is RepositoryProvider.GITHUB_APP
    with pytest.raises(ValueError):
        RepositoryProvider("bogus")


def test_ingest_status_membership_enforced() -> None:
    assert IngestStatus("ready") is IngestStatus.READY
    with pytest.raises(ValueError):
        IngestStatus("bogus")


def test_repo_redaction_state_membership_enforced() -> None:
    assert RepoRedactionState("clean") is RepoRedactionState.CLEAN
    with pytest.raises(ValueError):
        RepoRedactionState("bogus")


def test_symbol_kind_membership_enforced() -> None:
    assert SymbolKind("orm_field") is SymbolKind.ORM_FIELD
    with pytest.raises(ValueError):
        SymbolKind("bogus")


def test_match_engine_membership_enforced() -> None:
    assert MatchEngine("lexical") is MatchEngine.LEXICAL
    with pytest.raises(ValueError):
        MatchEngine("bogus")


def test_repository_provider_value_set_matches_migration() -> None:
    assert {member.value for member in RepositoryProvider} == {
        "github_app",
        "zip_upload",
        "sample_fixture",
    }


def test_ingest_status_value_set_matches_migration() -> None:
    assert {member.value for member in IngestStatus} == {
        "queued",
        "ready",
        "partial",
        "failed",
    }


def test_repo_redaction_state_value_set_matches_migration() -> None:
    assert {member.value for member in RepoRedactionState} == {
        "clean",
        "redacted",
        "blocked",
        "unknown",
    }


def test_symbol_kind_value_set_matches_migration() -> None:
    assert {member.value for member in SymbolKind} == {
        "table",
        "column",
        "index",
        "constraint",
        "orm_field",
        "sql_reference",
        "unknown",
    }


def test_match_engine_value_set_matches_task() -> None:
    assert {member.value for member in MatchEngine} == {
        "exact_symbol",
        "ast_derived",
        "lexical",
        "orm_metadata",
        "unknown",
    }
