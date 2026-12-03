from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity

_OBSERVED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
_CREATED_AT = datetime(2026, 12, 2, 12, 1, tzinfo=UTC)


def _make_evidence() -> Evidence:
    return Evidence(
        tenant_id=uuid4(),
        id=uuid4(),
        analysis_id=uuid4(),
        evidence_type=EvidenceType.CATALOG,
        source_ref={"template": "catalog_columns", "schema": "public"},
        observed_at=_OBSERVED_AT,
        source_version="18.7",
        content_hash=b"\x01" * 32,
        redacted_excerpt='column "email" of table "users"',
        structured_value={"column": "email", "type": "text"},
        validity=EvidenceValidity.VALID,
        created_at=_CREATED_AT,
    )


def test_evidence_valid_construction() -> None:
    evidence = _make_evidence()
    assert evidence.evidence_type is EvidenceType.CATALOG
    assert evidence.validity is EvidenceValidity.VALID
    assert evidence.source_version == "18.7"
    assert evidence.content_hash == b"\x01" * 32
    assert evidence.source_ref["template"] == "catalog_columns"
    assert evidence.structured_value["column"] == "email"
    assert evidence.redacted_excerpt is not None


def test_evidence_optional_fields_accept_none() -> None:
    evidence = replace(_make_evidence(), source_version=None, redacted_excerpt=None)
    assert evidence.source_version is None
    assert evidence.redacted_excerpt is None


def test_observed_at_rejects_naive() -> None:
    evidence = _make_evidence()
    naive = datetime(2026, 12, 2, 12, 0)
    with pytest.raises(ValueError):
        replace(evidence, observed_at=naive)


def test_observed_at_rejects_non_utc_offset() -> None:
    evidence = _make_evidence()
    offset = timezone(timedelta(hours=2))
    with pytest.raises(ValueError):
        replace(evidence, observed_at=datetime(2026, 12, 2, 12, 0, tzinfo=offset))


def test_created_at_rejects_naive() -> None:
    evidence = _make_evidence()
    naive = datetime(2026, 12, 2, 12, 1)
    with pytest.raises(ValueError):
        replace(evidence, created_at=naive)


def test_created_at_rejects_non_utc_offset() -> None:
    evidence = _make_evidence()
    offset = timezone(timedelta(hours=-5))
    with pytest.raises(ValueError):
        replace(evidence, created_at=datetime(2026, 12, 2, 12, 1, tzinfo=offset))


def test_empty_content_hash_raises() -> None:
    evidence = _make_evidence()
    with pytest.raises(ValueError):
        replace(evidence, content_hash=b"")


def test_evidence_type_membership_enforced() -> None:
    assert EvidenceType("query_stat") is EvidenceType.QUERY_STAT
    with pytest.raises(ValueError):
        EvidenceType("bogus")


def test_evidence_validity_membership_enforced() -> None:
    assert EvidenceValidity("conflicted") is EvidenceValidity.CONFLICTED
    with pytest.raises(ValueError):
        EvidenceValidity("bogus")


def test_evidence_type_value_set_matches_migration() -> None:
    assert {member.value for member in EvidenceType} == {
        "migration_ast",
        "catalog",
        "query_stat",
        "activity_snapshot",
        "repository_reference",
        "runbook",
        "sandbox_plan",
        "rule_calculation",
    }


def test_evidence_validity_value_set_matches_migration() -> None:
    assert {member.value for member in EvidenceValidity} == {
        "valid",
        "partial",
        "stale",
        "conflicted",
        "invalid",
    }


def test_evidence_is_immutable() -> None:
    evidence = _make_evidence()
    with pytest.raises(FrozenInstanceError):
        evidence.validity = EvidenceValidity.STALE  # type: ignore[misc]
