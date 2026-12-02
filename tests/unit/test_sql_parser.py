from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from schemadrift_core.analysis.parser.adapter import (
    PARSER_VERSION,
    ParsedStatement,
    ParseOutcome,
    SourceSpan,
    parse_migration,
    to_parse_result,
)
from schemadrift_core.analysis.parser.guard import (
    ParseProvenance,
    ParseStatus,
    SafetyClaim,
    assert_primary_parser,
)


def test_parser_version_is_pinned() -> None:
    assert PARSER_VERSION == "1.0.0"


def test_drop_column_single_statement() -> None:
    outcome = parse_migration("ALTER TABLE public.users DROP COLUMN email;", target_major=18)
    assert isinstance(outcome, ParseOutcome)
    assert outcome.provenance is ParseProvenance.AST_PARSER
    assert outcome.status is ParseStatus.COMPLETE
    assert outcome.parser_version == PARSER_VERSION
    assert len(outcome.statements) == 1
    statement = outcome.statements[0]
    assert isinstance(statement, ParsedStatement)
    assert statement.kind == "DROP COLUMN"
    assert "public.users.email" in statement.identifiers
    assert statement.span.line == 1
    assert statement.span.column == 1
    assert statement.span.start == 0
    assert statement.span.end > statement.span.start


def test_drop_column_span_multiline() -> None:
    sql = "-- leading comment\nALTER TABLE public.users\n  DROP COLUMN email;"
    outcome = parse_migration(sql, target_major=18)
    statement = outcome.statements[0]
    assert statement.span.line == 2
    assert statement.span.column == 1


def test_multi_statement_is_ordered() -> None:
    sql = (
        "CREATE TABLE public.a (id int);\n"
        "ALTER TABLE public.a ADD COLUMN b text;\n"
        "CREATE INDEX idx_a ON public.a (id);"
    )
    outcome = parse_migration(sql, target_major=18)
    assert outcome.status is ParseStatus.COMPLETE
    kinds = [statement.kind for statement in outcome.statements]
    assert kinds == ["CREATE TABLE", "ADD COLUMN", "CREATE INDEX"]
    assert "public.a.b" in outcome.statements[1].identifiers
    assert "public.a" in outcome.statements[2].dependencies


def test_create_index_concurrently_kind() -> None:
    sql = "CREATE INDEX CONCURRENTLY idx_users ON public.users (id);"
    outcome = parse_migration(sql, target_major=18)
    assert outcome.statements[0].kind == "CREATE INDEX CONCURRENTLY"


def test_set_not_null_kind() -> None:
    sql = "ALTER TABLE public.users ALTER COLUMN email SET NOT NULL;"
    outcome = parse_migration(sql, target_major=18)
    assert outcome.statements[0].kind == "SET NOT NULL"
    assert "public.users.email" in outcome.statements[0].identifiers


def test_alter_column_type_kind() -> None:
    sql = "ALTER TABLE public.users ALTER COLUMN age TYPE bigint;"
    outcome = parse_migration(sql, target_major=18)
    assert outcome.statements[0].kind == "ALTER COLUMN TYPE"


def test_add_constraint_kind_and_dependency() -> None:
    sql = (
        "ALTER TABLE public.orders "
        "ADD CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES public.users (id);"
    )
    outcome = parse_migration(sql, target_major=18)
    statement = outcome.statements[0]
    assert statement.kind == "ADD CONSTRAINT"
    assert "public.orders.fk_user" in statement.identifiers
    assert "public.users" in statement.dependencies


def test_rename_kind() -> None:
    sql = "ALTER TABLE public.users RENAME COLUMN email TO email_address;"
    outcome = parse_migration(sql, target_major=18)
    statement = outcome.statements[0]
    assert statement.kind == "RENAME"
    assert "public.users.email" in statement.identifiers
    assert "email_address" in statement.identifiers


def test_drop_table_kind() -> None:
    outcome = parse_migration("DROP TABLE IF EXISTS public.users;", target_major=18)
    statement = outcome.statements[0]
    assert statement.kind == "DROP TABLE"
    assert "public.users" in statement.identifiers


def test_unsupported_newer_syntax_is_not_safe() -> None:
    sql = "CREATE UNIQUE INDEX uq ON public.users (email) NULLS NOT DISTINCT;"
    outcome = parse_migration(sql, target_major=14)
    assert outcome.status is ParseStatus.UNSUPPORTED
    assert "span" in outcome.diagnostics
    span = outcome.diagnostics["span"]
    assert span["line"] == 1
    result = to_parse_result(outcome)
    assert result.provenance is ParseProvenance.AST_PARSER
    assert result.safety_claim is SafetyClaim.UNKNOWN
    assert result.safety_claim is not SafetyClaim.SAFE


def test_newer_syntax_supported_on_target_major() -> None:
    sql = "CREATE UNIQUE INDEX uq ON public.users (email) NULLS NOT DISTINCT;"
    outcome = parse_migration(sql, target_major=15)
    assert outcome.status is ParseStatus.COMPLETE


def test_unclassifiable_statement_is_unsupported() -> None:
    outcome = parse_migration("VACUUM ANALYZE;", target_major=18)
    assert outcome.status is ParseStatus.UNSUPPORTED
    assert outcome.statements[0].kind == "UNKNOWN"
    assert "span" in outcome.diagnostics
    assert to_parse_result(outcome).safety_claim is not SafetyClaim.SAFE


def test_assert_primary_parser_passes_for_outcome() -> None:
    outcome = parse_migration("ALTER TABLE public.t ADD COLUMN c int;", target_major=18)
    result = to_parse_result(outcome)
    assert assert_primary_parser(result) is None


def test_empty_input_is_handled() -> None:
    outcome = parse_migration("", target_major=18)
    assert outcome.status is ParseStatus.COMPLETE
    assert outcome.statements == ()
    assert outcome.diagnostics.get("reason") == "empty_input"


def test_whitespace_only_input_is_handled() -> None:
    outcome = parse_migration("   \n\t  ", target_major=18)
    assert outcome.status is ParseStatus.COMPLETE
    assert outcome.statements == ()


def test_nul_byte_is_invalid() -> None:
    outcome = parse_migration("SELECT 1;\x00", target_major=18)
    assert outcome.status is ParseStatus.INVALID


def test_unterminated_string_is_invalid_with_span() -> None:
    outcome = parse_migration("ALTER TABLE t ADD COLUMN c text DEFAULT 'x;", target_major=18)
    assert outcome.status is ParseStatus.INVALID
    assert "span" in outcome.diagnostics


def test_statements_are_immutable() -> None:
    outcome = parse_migration("DROP TABLE public.t;", target_major=18)
    statement = outcome.statements[0]
    with pytest.raises(FrozenInstanceError):
        statement.kind = "OTHER"  # type: ignore[misc]


def test_span_is_immutable() -> None:
    span = SourceSpan(start=0, end=1, line=1, column=1)
    with pytest.raises(FrozenInstanceError):
        span.start = 5  # type: ignore[misc]


def test_outcome_is_immutable() -> None:
    outcome = parse_migration("DROP TABLE public.t;", target_major=18)
    with pytest.raises(FrozenInstanceError):
        outcome.status = ParseStatus.UNSUPPORTED  # type: ignore[misc]
