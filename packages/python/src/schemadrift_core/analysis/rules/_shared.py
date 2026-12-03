from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

from schemadrift_core.analysis.parser.spans import ParsedStatement, SourceSpan
from schemadrift_core.analysis.rules.engine import RuleContext
from schemadrift_core.analysis.rules.graph import MAX_NODES
from schemadrift_core.analysis.rules.lock_matrix import assess_lock
from schemadrift_core.domain.evidence import Evidence, EvidenceType
from schemadrift_core.domain.finding import (
    Confidence,
    Finding,
    FindingStatus,
    Reversibility,
    Severity,
)

RULE_VERSION = "1.0.0"

RULE_DROP_COLUMN_REFERENCED = "DROP_COLUMN_REFERENCED"
RULE_DROP_TABLE_REFERENCED = "DROP_TABLE_REFERENCED"
RULE_ALTER_COLUMN_TYPE_REWRITE = "ALTER_COLUMN_TYPE_REWRITE"
RULE_SET_NOT_NULL = "SET_NOT_NULL"
RULE_CREATE_INDEX_CONCURRENTLY = "CREATE_INDEX_CONCURRENTLY"
RULE_ADD_FK_CONSTRAINT = "ADD_FK_CONSTRAINT"
RULE_RENAME_COLUMN = "RENAME_COLUMN"
RULE_UNMODELED_STATEMENT = "UNMODELED_STATEMENT"

_ID_NAMESPACE = UUID("0197f3b2-0000-4000-8000-0000000000ff")
_FALLBACK_TENANT = UUID("0197f3b2-0000-4000-8000-0000000000f1")
_FALLBACK_ANALYSIS = UUID("0197f3b2-0000-4000-8000-0000000000f2")
_FALLBACK_CREATED_AT = datetime(1970, 1, 1, tzinfo=UTC)
_EXPAND_CONTRACT: Mapping[str, Any] = {"strategy": "expand_contract"}

_SEVERITY: dict[str, Severity] = {
    RULE_DROP_COLUMN_REFERENCED: Severity.HIGH,
    RULE_DROP_TABLE_REFERENCED: Severity.CRITICAL,
    RULE_ALTER_COLUMN_TYPE_REWRITE: Severity.HIGH,
    RULE_SET_NOT_NULL: Severity.MEDIUM,
    RULE_CREATE_INDEX_CONCURRENTLY: Severity.LOW,
    RULE_ADD_FK_CONSTRAINT: Severity.MEDIUM,
    RULE_RENAME_COLUMN: Severity.HIGH,
    RULE_UNMODELED_STATEMENT: Severity.INFO,
}

_MODELED_KINDS = frozenset(
    {
        "DROP COLUMN",
        "DROP TABLE",
        "ALTER COLUMN TYPE",
        "SET NOT NULL",
        "CREATE INDEX CONCURRENTLY",
        "ADD CONSTRAINT",
        "RENAME",
    }
)


@dataclass(frozen=True, slots=True)
class _FunctionRule:
    rule_id: str
    rule_version: str
    evaluate_fn: Callable[[RuleContext], tuple[Finding, ...]]

    def evaluate(self, ctx: RuleContext) -> tuple[Finding, ...]:
        return self.evaluate_fn(ctx)


def _identity(ctx: RuleContext) -> tuple[UUID, UUID, datetime]:
    if not ctx.evidence:
        return _FALLBACK_TENANT, _FALLBACK_ANALYSIS, _FALLBACK_CREATED_AT
    ordered = sorted(ctx.evidence.values(), key=lambda item: item.id)
    created_at = max(item.observed_at for item in ordered)
    return ordered[0].tenant_id, ordered[0].analysis_id, created_at


def _make_id(rule_id: str, statement: ParsedStatement) -> UUID:
    key = f"{rule_id}|{statement.span.start}|{statement.span.end}|{','.join(statement.identifiers)}"
    return uuid5(_ID_NAMESPACE, key)


def _span_dict(span: SourceSpan) -> dict[str, int]:
    return {"start": span.start, "end": span.end, "line": span.line, "column": span.column}


_LOCK_KIND_BY_KIND = {
    "ADD CONSTRAINT": "ADD FK",
    "RENAME": "RENAME",
}


def _lock_recommendation(ctx: RuleContext, kind: str) -> dict[str, Any]:
    assessment = assess_lock(_LOCK_KIND_BY_KIND.get(kind, kind), target_major=ctx.target_major)
    return {
        "lock": {
            "mode": assessment.mode.value if assessment.mode else None,
            "impact": assessment.impact.value,
            "blocks": list(assessment.blocks),
            "reason_code": assessment.reason_code,
            "versioned": assessment.versioned,
        }
    }


def _compatibility(ctx: RuleContext, kind: str) -> dict[str, Any]:
    supported = kind in _MODELED_KINDS
    return {
        "target_major": ctx.target_major,
        "status": "supported" if supported else "unknown",
    }


def _resolve_reference(ctx: RuleContext, identifier: str) -> tuple[bool, bool]:
    """Resolve an identifier against catalog evidence.

    Returns ``(resolved, ambiguous)``. With no catalog evidence the reference is
    left unresolved (not ambiguous). Multiple catalog matches are ambiguous and
    MUST remain unresolved.
    """
    if not identifier:
        return False, False
    catalogs = [
        evidence
        for evidence in ctx.evidence.values()
        if evidence.evidence_type is EvidenceType.CATALOG
    ]
    if not catalogs:
        return False, False
    matches = 0
    for evidence in catalogs:
        for name in _strings(evidence.structured_value):
            if (
                identifier == name
                or identifier.endswith(f".{name}")
                or name.endswith(f".{identifier}")
            ):
                matches += 1
    if matches == 0:
        return False, False
    if matches > 1:
        return False, True
    return True, False


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        collected: list[str] = []
        for item in value.values():
            collected.extend(_strings(item))
        return collected
    if isinstance(value, (list, tuple)):
        collected = []
        for item in value:
            collected.extend(_strings(item))
        return collected
    return []


def _mentions(evidence: Evidence, identifier: str) -> bool:
    if not identifier:
        return False
    for source in (evidence.structured_value, evidence.source_ref):
        if any(identifier in value for value in _strings(source)):
            return True
    return False


def _supporting(ctx: RuleContext, identifier: str) -> tuple[UUID, ...]:
    ids = [evidence.id for evidence in ctx.evidence.values() if _mentions(evidence, identifier)]
    return tuple(sorted(ids))


def _referenced(ctx: RuleContext) -> frozenset[str]:
    referenced: set[str] = set()
    for statement in ctx.statements:
        for identifier in statement.identifiers:
            referenced.update(ctx.graph.reachable(identifier, max_depth=MAX_NODES))
    return frozenset(referenced)


def _affected(statement: ParsedStatement) -> tuple[Mapping[str, Any], ...]:
    return tuple({"kind": "column", "name": name} for name in statement.identifiers)


def _build(
    ctx: RuleContext,
    rule_id: str,
    statement: ParsedStatement,
    *,
    title: str,
    status: FindingStatus,
    confidence: Confidence,
    summary: str,
    recommendation: Mapping[str, Any],
    reversibility: Reversibility,
    unresolved: tuple[str, ...],
) -> Finding:
    tenant_id, analysis_id, created_at = _identity(ctx)
    merged: dict[str, Any] = dict(recommendation)
    merged.setdefault("compatibility", _compatibility(ctx, statement.kind))
    return Finding(
        tenant_id=tenant_id,
        id=_make_id(rule_id, statement),
        analysis_id=analysis_id,
        rule_id=rule_id,
        rule_version=RULE_VERSION,
        title=title,
        severity=_SEVERITY[rule_id],
        confidence=confidence,
        status=status,
        summary=summary,
        affected_objects=_affected(statement),
        source_span=_span_dict(statement.span),
        recommendation=merged,
        reversibility=reversibility,
        unresolved_assumptions=unresolved,
        created_at=created_at,
    )


def _destructive_status(
    ctx: RuleContext, identifier: str, referenced: frozenset[str]
) -> tuple[FindingStatus, Confidence]:
    if identifier in referenced and _supporting(ctx, identifier):
        return FindingStatus.CONFIRMED, Confidence.HIGH
    return FindingStatus.UNKNOWN, Confidence.UNKNOWN


def _drop_findings(ctx: RuleContext, *, kind: str, rule_id: str, title: str) -> tuple[Finding, ...]:
    referenced = _referenced(ctx)
    findings: list[Finding] = []
    for statement in ctx.statements:
        if statement.kind != kind:
            continue
        identifier = statement.identifiers[0] if statement.identifiers else ""
        status, confidence = _destructive_status(ctx, identifier, referenced)
        _, ambiguous = _resolve_reference(ctx, identifier)
        if ambiguous:
            status, confidence = FindingStatus.UNKNOWN, Confidence.UNKNOWN
        unresolved: tuple[str, ...]
        if ambiguous:
            unresolved = ("ambiguous reference",)
        elif status is FindingStatus.CONFIRMED:
            unresolved = ("no live writer observed",)
        else:
            unresolved = ("missing supporting evidence",)
        findings.append(
            _build(
                ctx,
                rule_id,
                statement,
                title=title,
                status=status,
                confidence=confidence,
                summary=f"Dropping {identifier} is destructive and needs backup/restore.",
                recommendation={
                    **_EXPAND_CONTRACT,
                    "reversibility": "backup_restore",
                    **_lock_recommendation(ctx, kind),
                },
                reversibility=Reversibility.BACKUP_RESTORE_REQUIRED,
                unresolved=unresolved,
            )
        )
    return tuple(findings)


def _gated_findings(
    ctx: RuleContext,
    *,
    kind: str,
    rule_id: str,
    title: str,
    summary: str,
    reversibility: Reversibility,
) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for statement in ctx.statements:
        if statement.kind != kind:
            continue
        identifier = statement.identifiers[0] if statement.identifiers else ""
        supported = bool(_supporting(ctx, identifier))
        findings.append(
            _build(
                ctx,
                rule_id,
                statement,
                title=title,
                status=FindingStatus.CONFIRMED if supported else FindingStatus.UNKNOWN,
                confidence=Confidence.HIGH if supported else Confidence.UNKNOWN,
                summary=summary.format(identifier=identifier),
                recommendation={**_EXPAND_CONTRACT, **_lock_recommendation(ctx, kind)},
                reversibility=reversibility,
                unresolved=("missing supporting evidence",) if not supported else (),
            )
        )
    return tuple(findings)
