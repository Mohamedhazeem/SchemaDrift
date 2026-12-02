from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

_ZERO = timedelta(0)


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class FindingStatus(StrEnum):
    CONFIRMED = "confirmed"
    LIKELY = "likely"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class Reversibility(StrEnum):
    REVERSIBLE = "reversible"
    FORWARD_FIX_ONLY = "forward_fix_only"
    BACKUP_RESTORE_REQUIRED = "backup_restore_required"
    UNKNOWN = "unknown"


class EvidenceRelation(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    CONTEXT = "context"


def _require_utc(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) != _ZERO:
        raise ValueError(f"{field} must be timezone-aware UTC")


@dataclass(frozen=True, slots=True)
class Finding:
    tenant_id: UUID
    id: UUID
    analysis_id: UUID
    rule_id: str
    rule_version: str
    title: str
    severity: Severity
    confidence: Confidence
    status: FindingStatus
    summary: str
    affected_objects: tuple[Mapping[str, Any], ...]
    source_span: Mapping[str, Any] | None
    recommendation: Mapping[str, Any]
    reversibility: Reversibility
    unresolved_assumptions: tuple[str, ...]
    created_at: datetime

    def __post_init__(self) -> None:
        _require_utc(self.created_at, "created_at")
        if not self.rule_id:
            raise ValueError("rule_id must be non-empty")
        if not self.title:
            raise ValueError("title must be non-empty")


@dataclass(frozen=True, slots=True)
class FindingEvidence:
    tenant_id: UUID
    finding_id: UUID
    evidence_id: UUID
    relation: EvidenceRelation


def has_support_or_unknown(finding: Finding, links: Sequence[FindingEvidence]) -> bool:
    if finding.status is FindingStatus.UNKNOWN:
        return True
    return any(link.relation is EvidenceRelation.SUPPORTS for link in links)


__all__ = [
    "Confidence",
    "EvidenceRelation",
    "Finding",
    "FindingEvidence",
    "FindingStatus",
    "Reversibility",
    "Severity",
    "has_support_or_unknown",
]
