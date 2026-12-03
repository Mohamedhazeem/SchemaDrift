from __future__ import annotations

from schemadrift_core.analysis.rules._shared import (
    RULE_DROP_COLUMN_REFERENCED,
    RULE_DROP_TABLE_REFERENCED,
    _drop_findings,
)
from schemadrift_core.analysis.rules.engine import RuleContext
from schemadrift_core.domain.finding import Finding


def evaluate_drop_column_referenced(ctx: RuleContext) -> tuple[Finding, ...]:
    return _drop_findings(
        ctx,
        kind="DROP COLUMN",
        rule_id=RULE_DROP_COLUMN_REFERENCED,
        title="Dropped column is referenced",
    )


def evaluate_drop_table_referenced(ctx: RuleContext) -> tuple[Finding, ...]:
    return _drop_findings(
        ctx,
        kind="DROP TABLE",
        rule_id=RULE_DROP_TABLE_REFERENCED,
        title="Dropped table is referenced",
    )
