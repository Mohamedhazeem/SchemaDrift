from __future__ import annotations

from schemadrift_core.analysis.rules._shared import (
    _MODELED_KINDS,
    RULE_UNMODELED_STATEMENT,
    _build,
)
from schemadrift_core.analysis.rules.engine import RuleContext
from schemadrift_core.domain.finding import (
    Confidence,
    Finding,
    FindingStatus,
    Reversibility,
)


def evaluate_unmodeled_statement(ctx: RuleContext) -> tuple[Finding, ...]:
    findings: list[Finding] = []
    for statement in ctx.statements:
        if statement.kind in _MODELED_KINDS:
            continue
        findings.append(
            _build(
                ctx,
                RULE_UNMODELED_STATEMENT,
                statement,
                title="Statement kind is not modeled by any rule",
                status=FindingStatus.UNKNOWN,
                confidence=Confidence.UNKNOWN,
                summary=f"No rule models statement kind {statement.kind!r}; impact unknown.",
                recommendation={"strategy": "manual_review"},
                reversibility=Reversibility.UNKNOWN,
                unresolved=("unmodeled statement kind",),
            )
        )
    return tuple(findings)
