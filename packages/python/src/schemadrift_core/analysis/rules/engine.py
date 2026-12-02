from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from schemadrift_core.analysis.parser.spans import ParsedStatement
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.domain.evidence import Evidence
from schemadrift_core.domain.finding import Finding

_CONTRACT_REQUIRED = frozenset(
    {
        "id",
        "rule_id",
        "rule_version",
        "title",
        "severity",
        "confidence",
        "status",
        "summary",
        "affected_objects",
        "evidence_ids",
        "reversibility",
    }
)
_CONTRACT_OPTIONAL = frozenset({"source_span", "recommendation", "unresolved_assumptions"})
_SEVERITIES = frozenset({"critical", "high", "medium", "low", "info"})
_CONFIDENCES = frozenset({"high", "medium", "low", "unknown"})
_STATUSES = frozenset({"confirmed", "likely", "unknown", "not_applicable"})
_REVERSIBILITIES = frozenset(
    {"reversible", "forward_fix_only", "backup_restore_required", "unknown"}
)


@dataclass(frozen=True, slots=True)
class RuleContext:
    statements: tuple[ParsedStatement, ...]
    evidence: Mapping[UUID, Evidence]
    graph: DependencyGraph
    target_major: int
    rule_set_version: str


class Rule(Protocol):
    @property
    def rule_id(self) -> str: ...

    @property
    def rule_version(self) -> str: ...

    def evaluate(self, ctx: RuleContext) -> tuple[Finding, ...]: ...


def _span_start(finding: Finding) -> int:
    if finding.source_span is None:
        return -1
    return int(finding.source_span["start"])


@dataclass(frozen=True, slots=True)
class RuleEngine:
    rules: tuple[Rule, ...]

    def run(self, ctx: RuleContext) -> tuple[Finding, ...]:
        collected: list[Finding] = []
        for rule in self.rules:
            collected.extend(rule.evaluate(ctx))
        collected.sort(key=lambda finding: (finding.rule_id, _span_start(finding), str(finding.id)))
        return tuple(collected)


def _assert_contract(payload: Mapping[str, Any]) -> None:
    keys = set(payload)
    if not keys >= _CONTRACT_REQUIRED:
        raise ValueError(f"contract missing required keys: {sorted(_CONTRACT_REQUIRED - keys)}")
    extra = keys - _CONTRACT_REQUIRED - _CONTRACT_OPTIONAL
    if extra:
        raise ValueError(f"contract has unexpected keys: {sorted(extra)}")
    if payload["severity"] not in _SEVERITIES:
        raise ValueError(f"invalid severity: {payload['severity']!r}")
    if payload["confidence"] not in _CONFIDENCES:
        raise ValueError(f"invalid confidence: {payload['confidence']!r}")
    if payload["status"] not in _STATUSES:
        raise ValueError(f"invalid status: {payload['status']!r}")
    if payload["reversibility"] not in _REVERSIBILITIES:
        raise ValueError(f"invalid reversibility: {payload['reversibility']!r}")


def to_contract_finding(finding: Finding) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(finding.id),
        "rule_id": finding.rule_id,
        "rule_version": finding.rule_version,
        "title": finding.title,
        "severity": finding.severity.value,
        "confidence": finding.confidence.value,
        "status": finding.status.value,
        "summary": finding.summary,
        "affected_objects": [dict(obj) for obj in finding.affected_objects],
        "source_span": dict(finding.source_span) if finding.source_span is not None else None,
        "evidence_ids": [],
        "recommendation": dict(finding.recommendation),
        "reversibility": finding.reversibility.value,
        "unresolved_assumptions": list(finding.unresolved_assumptions),
    }
    _assert_contract(payload)
    return payload


__all__ = [
    "Rule",
    "RuleContext",
    "RuleEngine",
    "to_contract_finding",
]
