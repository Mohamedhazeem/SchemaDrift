from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

_SCHEMA_VERSION = "1.0.0"


class ReportStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"
    AWAITING_APPROVAL = "awaiting_approval"
    CANCELLED = "cancelled"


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


_DESTRUCTIVE_REVERSIBILITY = frozenset(
    {Reversibility.FORWARD_FIX_ONLY, Reversibility.BACKUP_RESTORE_REQUIRED}
)


@dataclass(frozen=True, slots=True)
class Finding:
    id: str
    rule_id: str
    title: str
    severity: Severity
    confidence: Confidence
    status: FindingStatus
    summary: str
    affected_objects: tuple[Mapping[str, Any], ...]
    source_span: Mapping[str, Any] | None
    evidence_ids: tuple[str, ...]
    recommendation: Mapping[str, Any]
    reversibility: Reversibility
    unresolved_assumptions: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "title": self.title,
            "severity": self.severity.value,
            "confidence": self.confidence.value,
            "status": self.status.value,
            "summary": self.summary,
            "affected_objects": [dict(obj) for obj in self.affected_objects],
            "source_span": dict(self.source_span) if self.source_span is not None else None,
            "evidence_ids": list(self.evidence_ids),
            "recommendation": dict(self.recommendation),
            "reversibility": self.reversibility.value,
            "unresolved_assumptions": list(self.unresolved_assumptions),
        }


@dataclass(frozen=True, slots=True)
class Report:
    schema_version: str
    analysis_id: str
    status: ReportStatus
    summary: Mapping[str, Any]
    overall_risk: str
    findings: tuple[Finding, ...]
    evidence: tuple[Mapping[str, Any], ...]
    coverage: Mapping[str, Any]
    limitations: tuple[str, ...]
    snapshot_ids: Mapping[str, Any]
    proposed_plan: Mapping[str, Any] | None
    sandbox_results: Mapping[str, Any] | None
    approval_history: tuple[Mapping[str, Any], ...]
    audit_refs: tuple[str, ...]
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "analysis_id": self.analysis_id,
            "status": self.status.value,
            "summary": dict(self.summary),
            "overall_risk": self.overall_risk,
            "findings": [finding.to_dict() for finding in self.findings],
            "evidence": [dict(item) for item in self.evidence],
            "coverage": dict(self.coverage),
            "limitations": list(self.limitations),
            "snapshot_ids": dict(self.snapshot_ids),
            "proposed_plan": dict(self.proposed_plan) if self.proposed_plan is not None else None,
            "sandbox_results": (
                dict(self.sandbox_results) if self.sandbox_results is not None else None
            ),
            "approval_history": [dict(item) for item in self.approval_history],
            "audit_refs": list(self.audit_refs),
            "content_hash": self.content_hash,
        }


def _is_destructive(finding: Finding) -> bool:
    return finding.reversibility in _DESTRUCTIVE_REVERSIBILITY


def _validate_finding(finding: Finding) -> None:
    if not isinstance(finding.severity, Severity):
        raise ValueError(f"invalid severity: {finding.severity!r}")
    if not isinstance(finding.confidence, Confidence):
        raise ValueError(f"invalid confidence: {finding.confidence!r}")
    if not isinstance(finding.status, FindingStatus):
        raise ValueError(f"invalid finding status: {finding.status!r}")
    if not isinstance(finding.reversibility, Reversibility):
        raise ValueError(f"invalid reversibility: {finding.reversibility!r}")
    if (
        _is_destructive(finding)
        and not finding.evidence_ids
        and finding.status is not FindingStatus.UNKNOWN
    ):
        raise ValueError(
            f"SC-002: destructive finding {finding.id!r} needs evidence or status unknown"
        )


def _validate_sandbox_results(sandbox_results: Mapping[str, Any] | None) -> None:
    if sandbox_results is None:
        return
    if not isinstance(sandbox_results, Mapping):
        raise ValueError("sandbox_results must be a mapping or null")


def build_report(
    *,
    schema_version: str,
    analysis_id: str,
    status: ReportStatus,
    summary: Mapping[str, Any],
    overall_risk: str,
    findings: Sequence[Finding],
    evidence: Sequence[Mapping[str, Any]],
    coverage: Mapping[str, Any],
    limitations: Sequence[str],
    snapshot_ids: Mapping[str, Any],
    proposed_plan: Mapping[str, Any] | None,
    sandbox_results: Mapping[str, Any] | None = None,
    approval_history: Sequence[Mapping[str, Any]],
    audit_refs: Sequence[str],
    content_hash: str,
) -> Report:
    if not isinstance(status, ReportStatus):
        raise ValueError(f"invalid report status: {status!r}")
    _validate_sandbox_results(sandbox_results)
    checked = tuple(findings)
    for finding in checked:
        _validate_finding(finding)
    return Report(
        schema_version=schema_version or _SCHEMA_VERSION,
        analysis_id=analysis_id,
        status=status,
        summary=summary,
        overall_risk=overall_risk,
        findings=checked,
        evidence=tuple(evidence),
        coverage=coverage,
        limitations=tuple(limitations),
        snapshot_ids=snapshot_ids,
        proposed_plan=proposed_plan,
        sandbox_results=sandbox_results,
        approval_history=tuple(approval_history),
        audit_refs=tuple(audit_refs),
        content_hash=content_hash,
    )


__all__ = [
    "Confidence",
    "Finding",
    "FindingStatus",
    "Report",
    "ReportStatus",
    "Reversibility",
    "Severity",
    "build_report",
]
