from __future__ import annotations

from typing import Any

from schemadrift_core.analysis.parser.classifier import (
    _classify,
    _span,
    _split_statements,
)
from schemadrift_core.analysis.parser.guard import (
    ParseProvenance,
    ParseResult,
    ParseStatus,
    SafetyClaim,
)
from schemadrift_core.analysis.parser.spans import (
    ParsedStatement,
    ParseOutcome,
    SourceSpan,
)
from schemadrift_core.analysis.parser.tokenizer import _LexError, _tokenize

PARSER_VERSION = "1.0.0"


def _span_dict(span: SourceSpan) -> dict[str, int]:
    return {
        "start": span.start,
        "end": span.end,
        "line": span.line,
        "column": span.column,
    }


def parse_migration(sql: str, *, target_major: int) -> ParseOutcome:
    if "\x00" in sql:
        return ParseOutcome(
            provenance=ParseProvenance.AST_PARSER,
            status=ParseStatus.INVALID,
            parser_version=PARSER_VERSION,
            statements=(),
            diagnostics={"reason": "nul_byte"},
        )
    try:
        tokens = _tokenize(sql)
    except _LexError as exc:
        span = SourceSpan(start=exc.start, end=exc.end, line=exc.line, column=exc.column)
        return ParseOutcome(
            provenance=ParseProvenance.AST_PARSER,
            status=ParseStatus.INVALID,
            parser_version=PARSER_VERSION,
            statements=(),
            diagnostics={"reason": exc.message, "span": _span_dict(span)},
        )
    groups = _split_statements(tokens)
    statements: list[ParsedStatement] = []
    diagnostics: dict[str, Any] = {}
    unsupported = False
    for index, group in enumerate(groups):
        classification = _classify(group, target_major)
        statements.append(
            ParsedStatement(
                kind=classification.kind,
                identifiers=classification.identifiers,
                dependencies=classification.dependencies,
                span=_span(group),
                warnings=classification.warnings,
            )
        )
        if classification.unsupported_span is not None and not unsupported:
            unsupported = True
            diagnostics = {
                "reason": classification.reason,
                "span": _span_dict(classification.unsupported_span),
                "statement_index": index,
            }
    if not groups:
        diagnostics = {"reason": "empty_input"}
    status = ParseStatus.UNSUPPORTED if unsupported else ParseStatus.COMPLETE
    return ParseOutcome(
        provenance=ParseProvenance.AST_PARSER,
        status=status,
        parser_version=PARSER_VERSION,
        statements=tuple(statements),
        diagnostics=diagnostics,
    )


def to_parse_result(outcome: ParseOutcome) -> ParseResult:
    return ParseResult(
        provenance=ParseProvenance.AST_PARSER,
        status=outcome.status,
        safety_claim=SafetyClaim.UNKNOWN,
    )


__all__ = [
    "PARSER_VERSION",
    "ParseOutcome",
    "ParsedStatement",
    "SourceSpan",
    "parse_migration",
    "to_parse_result",
]
