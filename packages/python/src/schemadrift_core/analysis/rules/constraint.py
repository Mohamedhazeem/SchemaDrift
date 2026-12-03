from __future__ import annotations

from schemadrift_core.analysis.rules._shared import (
    RULE_ADD_FK_CONSTRAINT,
    RULE_ALTER_COLUMN_TYPE_REWRITE,
    RULE_RENAME_COLUMN,
    RULE_SET_NOT_NULL,
    _gated_findings,
)
from schemadrift_core.analysis.rules.engine import RuleContext
from schemadrift_core.domain.finding import Finding, Reversibility


def evaluate_alter_column_type_rewrite(ctx: RuleContext) -> tuple[Finding, ...]:
    return _gated_findings(
        ctx,
        kind="ALTER COLUMN TYPE",
        rule_id=RULE_ALTER_COLUMN_TYPE_REWRITE,
        title="Column type change rewrites the table",
        summary="Changing the type of {identifier} rewrites the table and locks writes.",
        reversibility=Reversibility.FORWARD_FIX_ONLY,
    )


def evaluate_set_not_null(ctx: RuleContext) -> tuple[Finding, ...]:
    return _gated_findings(
        ctx,
        kind="SET NOT NULL",
        rule_id=RULE_SET_NOT_NULL,
        title="SET NOT NULL requires a full scan and lock",
        summary="Setting {identifier} NOT NULL scans and locks the table.",
        reversibility=Reversibility.FORWARD_FIX_ONLY,
    )


def evaluate_add_fk_constraint(ctx: RuleContext) -> tuple[Finding, ...]:
    return _gated_findings(
        ctx,
        kind="ADD CONSTRAINT",
        rule_id=RULE_ADD_FK_CONSTRAINT,
        title="Foreign key constraint validates existing rows",
        summary="Adding {identifier} validates rows and locks writes.",
        reversibility=Reversibility.FORWARD_FIX_ONLY,
    )


def evaluate_rename_column(ctx: RuleContext) -> tuple[Finding, ...]:
    return _gated_findings(
        ctx,
        kind="RENAME",
        rule_id=RULE_RENAME_COLUMN,
        title="Column rename breaks existing references",
        summary="Renaming {identifier} breaks existing references until updated.",
        reversibility=Reversibility.FORWARD_FIX_ONLY,
    )
