from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from schemadrift_core.analysis.parser.guard import ParseProvenance, ParseStatus


@dataclass(frozen=True, slots=True)
class SourceSpan:
    start: int
    end: int
    line: int
    column: int


@dataclass(frozen=True, slots=True)
class ParsedStatement:
    kind: str
    identifiers: tuple[str, ...]
    dependencies: tuple[str, ...]
    span: SourceSpan
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ParseOutcome:
    provenance: ParseProvenance
    status: ParseStatus
    parser_version: str
    statements: tuple[ParsedStatement, ...]
    diagnostics: Mapping[str, Any]


__all__ = [
    "ParseOutcome",
    "ParsedStatement",
    "SourceSpan",
]
