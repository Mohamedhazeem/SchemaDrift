from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from schemadrift_core.analysis.evidence.verifier import VerificationResult, verify_findings
from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity
from schemadrift_core.domain.finding import (
    Confidence,
    EvidenceRelation,
    Finding,
    FindingEvidence,
    FindingStatus,
    Reversibility,
    Severity,
)

_CREATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
_TENANT = UUID("0197f3b2-0000-4000-8000-000000000001")
_ANALYSIS = UUID("0197f3b2-0000-4000-8000-000000000002")


def _make_finding(
    *,
    finding_id: UUID | None = None,
    status: FindingStatus = FindingStatus.CONFIRMED,
) -> Finding:
    return Finding(
        tenant_id=_TENANT,
        id=finding_id or uuid4(),
        analysis_id=_ANALYSIS,
        rule_id="destructive.drop_column",
        rule_version="rules-2.1",
        title="Dropping a referenced column",
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        status=status,
        summary="Column is referenced by the pinned snapshot.",
        affected_objects=({"kind": "column", "name": "users.email"},),
        source_span={"start": 10, "end": 42},
        recommendation={"strategy": "expand_contract"},
        reversibility=Reversibility.BACKUP_RESTORE_REQUIRED,
        unresolved_assumptions=("no live writer observed",),
        created_at=_CREATED_AT,
    )


def _make_evidence(
    *,
    evidence_id: UUID | None = None,
    validity: EvidenceValidity = EvidenceValidity.VALID,
) -> Evidence:
    return Evidence(
        tenant_id=_TENANT,
        id=evidence_id or uuid4(),
        analysis_id=_ANALYSIS,
        evidence_type=EvidenceType.CATALOG,
        source_ref={"template": "catalog_columns", "schema": "public"},
        observed_at=_CREATED_AT,
        source_version="18.7",
        content_hash=b"\x01" * 32,
        redacted_excerpt='column "email" of table "users"',
        structured_value={"column": "email", "type": "text"},
        validity=validity,
        created_at=_CREATED_AT,
    )


def _make_link(
    *,
    finding_id: UUID,
    evidence_id: UUID,
    relation: EvidenceRelation = EvidenceRelation.SUPPORTS,
) -> FindingEvidence:
    return FindingEvidence(
        tenant_id=_TENANT,
        finding_id=finding_id,
        evidence_id=evidence_id,
        relation=relation,
    )


def test_unknown_evidence_id_is_rejected_and_finding_downgraded() -> None:
    finding = _make_finding()
    missing_id = uuid4()
    link = _make_link(finding_id=finding.id, evidence_id=missing_id)
    result = verify_findings((finding,), {}, links=(link,))
    assert result.rejected_unknown_ids == (str(missing_id),)
    assert result.conflicts == ()
    assert len(result.verified) == 1
    assert result.verified[0].status is FindingStatus.UNKNOWN
    assert result.verified[0].rule_id == finding.rule_id
    assert finding.status is FindingStatus.CONFIRMED


def test_conflicted_validity_records_conflict_and_downgrades() -> None:
    finding = _make_finding()
    evidence_id = uuid4()
    evidence = {
        evidence_id: _make_evidence(evidence_id=evidence_id, validity=EvidenceValidity.CONFLICTED)
    }
    link = _make_link(finding_id=finding.id, evidence_id=evidence_id)
    result = verify_findings((finding,), evidence, links=(link,))
    assert result.conflicts == (str(evidence_id),)
    assert result.rejected_unknown_ids == ()
    assert result.verified[0].status is FindingStatus.UNKNOWN


def test_contradicts_relation_records_conflict_and_downgrades() -> None:
    finding = _make_finding()
    evidence_id = uuid4()
    evidence = {evidence_id: _make_evidence(evidence_id=evidence_id)}
    link = _make_link(
        finding_id=finding.id, evidence_id=evidence_id, relation=EvidenceRelation.CONTRADICTS
    )
    result = verify_findings((finding,), evidence, links=(link,))
    assert result.conflicts == (str(evidence_id),)
    assert result.rejected_unknown_ids == ()
    assert result.verified[0].status is FindingStatus.UNKNOWN


def test_valid_supporting_evidence_leaves_status_unchanged() -> None:
    finding = _make_finding(status=FindingStatus.LIKELY)
    evidence_id = uuid4()
    evidence = {evidence_id: _make_evidence(evidence_id=evidence_id)}
    link = _make_link(finding_id=finding.id, evidence_id=evidence_id)
    result = verify_findings((finding,), evidence, links=(link,))
    assert result.rejected_unknown_ids == ()
    assert result.conflicts == ()
    assert result.verified[0].status is FindingStatus.LIKELY
    assert result.verified[0] == finding


def test_unknown_status_never_upgrades_without_new_evidence() -> None:
    finding = _make_finding(status=FindingStatus.UNKNOWN)
    evidence_id = uuid4()
    evidence = {evidence_id: _make_evidence(evidence_id=evidence_id)}
    link = _make_link(finding_id=finding.id, evidence_id=evidence_id)
    result = verify_findings((finding,), evidence, links=(link,))
    assert result.verified[0].status is FindingStatus.UNKNOWN
    assert result.conflicts == ()
    assert result.rejected_unknown_ids == ()


def test_empty_findings_returns_empty_result() -> None:
    result = verify_findings((), {})
    assert result == VerificationResult(verified=(), rejected_unknown_ids=(), conflicts=())


def test_rejected_and_conflicts_are_deterministically_sorted() -> None:
    finding_a = _make_finding()
    finding_b = _make_finding()
    missing_high = UUID("0197f3b2-0000-4000-8000-0000000000ff")
    missing_low = UUID("0197f3b2-0000-4000-8000-000000000010")
    conflicted_high = UUID("0197f3b2-0000-4000-8000-0000000000fe")
    conflicted_low = UUID("0197f3b2-0000-4000-8000-000000000011")
    evidence = {
        conflicted_high: _make_evidence(
            evidence_id=conflicted_high, validity=EvidenceValidity.CONFLICTED
        ),
        conflicted_low: _make_evidence(
            evidence_id=conflicted_low, validity=EvidenceValidity.CONFLICTED
        ),
    }
    links = (
        _make_link(finding_id=finding_a.id, evidence_id=missing_high),
        _make_link(finding_id=finding_a.id, evidence_id=missing_low),
        _make_link(finding_id=finding_b.id, evidence_id=conflicted_high),
        _make_link(finding_id=finding_b.id, evidence_id=conflicted_low),
    )
    result = verify_findings((finding_a, finding_b), evidence, links=links)
    assert result.rejected_unknown_ids == tuple(sorted((str(missing_high), str(missing_low))))
    assert result.conflicts == tuple(sorted((str(conflicted_high), str(conflicted_low))))


def test_link_to_unknown_finding_is_ignored() -> None:
    finding = _make_finding()
    orphan = _make_link(finding_id=uuid4(), evidence_id=uuid4())
    result = verify_findings((finding,), {}, links=(orphan,))
    assert result.rejected_unknown_ids == ()
    assert result.conflicts == ()
    assert result.verified[0].status is FindingStatus.CONFIRMED


def test_result_is_immutable() -> None:
    result = verify_findings((), {})
    with pytest.raises(FrozenInstanceError):
        result.verified = ()  # type: ignore[misc]
