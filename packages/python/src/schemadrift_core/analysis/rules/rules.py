from __future__ import annotations

from schemadrift_core.analysis.rules._shared import (
    RULE_ADD_FK_CONSTRAINT,
    RULE_ALTER_COLUMN_TYPE_REWRITE,
    RULE_CREATE_INDEX_CONCURRENTLY,
    RULE_DROP_COLUMN_REFERENCED,
    RULE_DROP_TABLE_REFERENCED,
    RULE_RENAME_COLUMN,
    RULE_SET_NOT_NULL,
    RULE_UNMODELED_STATEMENT,
    RULE_VERSION,
    _FunctionRule,
)
from schemadrift_core.analysis.rules.constraint import (
    evaluate_add_fk_constraint,
    evaluate_alter_column_type_rewrite,
    evaluate_rename_column,
    evaluate_set_not_null,
)
from schemadrift_core.analysis.rules.destructive import (
    evaluate_drop_column_referenced,
    evaluate_drop_table_referenced,
)
from schemadrift_core.analysis.rules.engine import Rule
from schemadrift_core.analysis.rules.index import evaluate_create_index_concurrently
from schemadrift_core.analysis.rules.unmodeled import evaluate_unmodeled_statement

RULES: tuple[Rule, ...] = (
    _FunctionRule(RULE_DROP_COLUMN_REFERENCED, RULE_VERSION, evaluate_drop_column_referenced),
    _FunctionRule(RULE_DROP_TABLE_REFERENCED, RULE_VERSION, evaluate_drop_table_referenced),
    _FunctionRule(RULE_ALTER_COLUMN_TYPE_REWRITE, RULE_VERSION, evaluate_alter_column_type_rewrite),
    _FunctionRule(RULE_SET_NOT_NULL, RULE_VERSION, evaluate_set_not_null),
    _FunctionRule(RULE_CREATE_INDEX_CONCURRENTLY, RULE_VERSION, evaluate_create_index_concurrently),
    _FunctionRule(RULE_ADD_FK_CONSTRAINT, RULE_VERSION, evaluate_add_fk_constraint),
    _FunctionRule(RULE_RENAME_COLUMN, RULE_VERSION, evaluate_rename_column),
    _FunctionRule(RULE_UNMODELED_STATEMENT, RULE_VERSION, evaluate_unmodeled_statement),
)


__all__ = [
    "RULES",
    "RULE_ADD_FK_CONSTRAINT",
    "RULE_ALTER_COLUMN_TYPE_REWRITE",
    "RULE_CREATE_INDEX_CONCURRENTLY",
    "RULE_DROP_COLUMN_REFERENCED",
    "RULE_DROP_TABLE_REFERENCED",
    "RULE_RENAME_COLUMN",
    "RULE_SET_NOT_NULL",
    "RULE_UNMODELED_STATEMENT",
    "RULE_VERSION",
    "evaluate_add_fk_constraint",
    "evaluate_alter_column_type_rewrite",
    "evaluate_create_index_concurrently",
    "evaluate_drop_column_referenced",
    "evaluate_drop_table_referenced",
    "evaluate_rename_column",
    "evaluate_set_not_null",
    "evaluate_unmodeled_statement",
]
