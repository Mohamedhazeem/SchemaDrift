from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from schemadrift_core.domain.finding import (
    Confidence,
    EvidenceRelation,
    Finding,
    FindingEvidence,
    FindingStatus,
    Reversibility,
    Severity,
    has_support_or_unknown,
)

_CREATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def _make_finding() -> Finding:
    return Finding(
        tenant_id=uuid4(),
        id=uuid4(),
        analysis_id=uuid4(),
        rule_id="destructive.drop_column",
        rule_version="rules-2.1",
        title="Dropping a referenced column",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        status=FindingStatus.CONFIRMED,
        summary="Column is referenced by the pinned snapshot.",
        affected_objects=({"kind": "column", "name": "users.email"},),
        source_span={"start": 10, "end": 42},
        recommendation={"strategy": "expand_contract"},
        reversibility=Reversibility.BACKUP_RESTORE_REQUIRED,
        unresolved_assumptions=("no live writer observed",),
        created_at=_CREATED_AT,
    )


def _make_link(relation: EvidenceRelation) -> FindingEvidence:
    return FindingEvidence(
        tenant_id=uuid4(),
        finding_id=uuid4(),
        evidence_id=uuid4(),
        relation=relation,
    )


def test_finding_valid_construction() -> None:
    finding = _make_finding()
    assert finding.severity is Severity.HIGH
    assert finding.confidence is Confidence.HIGH
    assert finding.status is FindingStatus.CONFIRMED
    assert finding.reversibility is Reversibility.BACKUP_RESTORE_REQUIRED
    assert finding.rule_id == "destructive.drop_column"
    assert finding.affected_objects[0]["name"] == "users.email"
    assert finding.source_span is not None
    assert finding.source_span["start"] == 10
    assert finding.recommendation["strategy"] == "expand_contract"
    assert finding.unresolved_assumptions == ("no live writer observed",)


def test_finding_optional_source_span_accepts_none() -> None:
    finding = replace(_make_finding(), source_span=None)
    assert finding.source_span is None


def test_created_at_rejects_naive() -> None:
    finding = _make_finding()
    naive = datetime(2026, 12, 2, 12, 0)
    with pytest.raises(ValueError):
        replace(finding, created_at=naive)


def test_created_at_rejects_non_utc_offset() -> None:
    finding = _make_finding()
    offset = timezone(timedelta(hours=2))
    with pytest.raises(ValueError):
        replace(finding, created_at=datetime(2026, 12, 2, 12, 0, tzinfo=offset))


def test_empty_rule_id_raises() -> None:
    finding = _make_finding()
    with pytest.raises(ValueError):
        replace(finding, rule_id="")


def test_empty_title_raises() -> None:
    finding = _make_finding()
    with pytest.raises(ValueError):
        replace(finding, title="")


def test_finding_is_immutable() -> None:
    finding = _make_finding()
    with pytest.raises(FrozenInstanceError):
        finding.severity = Severity.LOW  # type: ignore[misc]


def test_finding_evidence_valid_construction() -> None:
    link = _make_link(EvidenceRelation.SUPPORTS)
    assert link.relation is EvidenceRelation.SUPPORTS
    assert link.finding_id != link.evidence_id


def test_finding_evidence_is_immutable() -> None:
    link = _make_link(EvidenceRelation.CONTEXT)
    with pytest.raises(FrozenInstanceError):
        link.relation = EvidenceRelation.SUPPORTS  # type: ignore[misc]


def test_severity_membership_enforced() -> None:
    assert Severity("critical") is Severity.CRITICAL
    with pytest.raises(ValueError):
        Severity("bogus")


def test_confidence_membership_enforced() -> None:
    assert Confidence("unknown") is Confidence.UNKNOWN
    with pytest.raises(ValueError):
        Confidence("bogus")


def test_finding_status_membership_enforced() -> None:
    assert FindingStatus("not_applicable") is FindingStatus.NOT_APPLICABLE
    with pytest.raises(ValueError):
        FindingStatus("bogus")


def test_reversibility_membership_enforced() -> None:
    assert Reversibility("forward_fix_only") is Reversibility.FORWARD_FIX_ONLY
    with pytest.raises(ValueError):
        Reversibility("bogus")


def test_evidence_relation_membership_enforced() -> None:
    assert EvidenceRelation("contradicts") is EvidenceRelation.CONTRADICTS
    with pytest.raises(ValueError):
        EvidenceRelation("bogus")


def test_severity_value_set_matches_migration() -> None:
    assert {member.value for member in Severity} == {
        "critical",
        "high",
        "medium",
        "low",
        "info",
    }


def test_confidence_value_set_matches_migration() -> None:
    assert {member.value for member in Confidence} == {
        "high",
        "medium",
        "low",
        "unknown",
    }


def test_finding_status_value_set_matches_migration() -> None:
    assert {member.value for member in FindingStatus} == {
        "confirmed",
        "likely",
        "unknown",
        "not_applicable",
    }


def test_reversibility_value_set_matches_migration() -> None:
    assert {member.value for member in Reversibility} == {
        "reversible",
        "forward_fix_only",
        "backup_restore_required",
        "unknown",
    }


def test_evidence_relation_value_set_matches_migration() -> None:
    assert {member.value for member in EvidenceRelation} == {
        "supports",
        "contradicts",
        "context",
    }


def test_has_support_or_unknown_true_for_supporting_link() -> None:
    finding = _make_finding()
    links: Sequence[FindingEvidence] = [
        _make_link(EvidenceRelation.CONTEXT),
        _make_link(EvidenceRelation.SUPPORTS),
    ]
    assert has_support_or_unknown(finding, links) is True


def test_has_support_or_unknown_true_for_unknown_status_without_links() -> None:
    finding = replace(_make_finding(), status=FindingStatus.UNKNOWN)
    assert has_support_or_unknown(finding, []) is True


def test_has_support_or_unknown_false_for_confirmed_without_support() -> None:
    finding = _make_finding()
    links: Sequence[FindingEvidence] = [_make_link(EvidenceRelation.CONTRADICTS)]
    assert has_support_or_unknown(finding, links) is False
    assert has_support_or_unknown(finding, []) is False
