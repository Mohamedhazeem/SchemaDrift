from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from uuid import UUID

from schemadrift_core.domain.evidence import Evidence, EvidenceValidity
from schemadrift_core.domain.finding import (
    EvidenceRelation,
    Finding,
    FindingEvidence,
    FindingStatus,
)


@dataclass(frozen=True, slots=True)
class VerificationResult:
    verified: tuple[Finding, ...]
    rejected_unknown_ids: tuple[str, ...]
    conflicts: tuple[str, ...]


def _downgrade(finding: Finding) -> Finding:
    if finding.status is FindingStatus.UNKNOWN:
        return finding
    return replace(finding, status=FindingStatus.UNKNOWN)


def verify_findings(
    findings: Sequence[Finding],
    evidence: Mapping[UUID, Evidence],
    *,
    links: Sequence[FindingEvidence] = (),
) -> VerificationResult:
    by_id: dict[UUID, Finding] = {finding.id: finding for finding in findings}
    downgraded: set[UUID] = set()
    rejected: set[str] = set()
    conflicts: set[str] = set()

    for link in links:
        if link.finding_id not in by_id:
            continue
        record = evidence.get(link.evidence_id)
        if record is None:
            rejected.add(str(link.evidence_id))
            downgraded.add(link.finding_id)
        elif (
            record.validity is EvidenceValidity.CONFLICTED
            or link.relation is EvidenceRelation.CONTRADICTS
        ):
            conflicts.add(str(link.evidence_id))
            downgraded.add(link.finding_id)

    verified = tuple(
        _downgrade(finding) if finding.id in downgraded else finding for finding in findings
    )
    return VerificationResult(
        verified=verified,
        rejected_unknown_ids=tuple(sorted(rejected)),
        conflicts=tuple(sorted(conflicts)),
    )


__all__ = [
    "VerificationResult",
    "verify_findings",
]
