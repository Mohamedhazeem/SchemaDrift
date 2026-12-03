from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from dataclasses import dataclass

from schemadrift_core.domain.repository import MatchEngine

MAX_FILES = 1000
MAX_BYTES = 1_048_576
MAX_SYMBOLS_PER_FILE = 500

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ORM_CALLABLES = frozenset({"Column", "Field", "field"})
_ORM_NAME_KEYWORDS = frozenset({"name", "db_column", "column_name", "field_name"})


@dataclass(frozen=True, slots=True)
class SymbolOccurrence:
    path: str
    line_start: int
    line_end: int
    match_engine: MatchEngine


@dataclass(frozen=True, slots=True)
class SymbolIndex:
    entries: Mapping[str, tuple[SymbolOccurrence, ...]]
    files_indexed: int
    files_skipped: int
    truncated: bool


def normalize_identifier(symbol: str) -> str:
    parts = symbol.split(".")
    normalized: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == '"' and part[-1] == '"':
            normalized.append(part[1:-1].replace('""', '"'))
        else:
            normalized.append(part.lower())
    return ".".join(normalized)


def _line_end(node: ast.AST, line_start: int) -> int:
    end = getattr(node, "end_lineno", None)
    return end if isinstance(end, int) and end >= line_start else line_start


def _add(
    results: list[tuple[str, SymbolOccurrence]],
    symbol: str,
    path: str,
    line_start: int,
    line_end: int,
    engine: MatchEngine,
) -> None:
    if len(results) >= MAX_SYMBOLS_PER_FILE:
        return
    normalized = normalize_identifier(symbol)
    if not normalized:
        return
    results.append((normalized, SymbolOccurrence(path, line_start, line_end, engine)))


def _index_orm_call(results: list[tuple[str, SymbolOccurrence]], node: ast.Call, path: str) -> None:
    func = node.func
    if isinstance(func, ast.Name):
        if func.id not in _ORM_CALLABLES:
            return
    elif isinstance(func, ast.Attribute):
        if func.attr not in _ORM_CALLABLES:
            return
    else:
        return
    line_start = node.lineno
    line_end = _line_end(node, line_start)
    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        _add(results, node.args[0].value, path, line_start, line_end, MatchEngine.ORM_METADATA)
    for keyword in node.keywords:
        if keyword.arg not in _ORM_NAME_KEYWORDS:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            _add(results, value.value, path, line_start, line_end, MatchEngine.ORM_METADATA)


def _index_python(path: str, content: str) -> list[tuple[str, SymbolOccurrence]]:
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return _index_lexical(path, content)
    results: list[tuple[str, SymbolOccurrence]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            line_start = node.lineno
            _add(
                results,
                node.name,
                path,
                line_start,
                _line_end(node, line_start),
                MatchEngine.EXACT_SYMBOL,
            )
        elif isinstance(node, ast.Attribute):
            _add(
                results,
                node.attr,
                path,
                node.lineno,
                _line_end(node, node.lineno),
                MatchEngine.AST_DERIVED,
            )
        elif isinstance(node, ast.Name):
            _add(
                results,
                node.id,
                path,
                node.lineno,
                _line_end(node, node.lineno),
                MatchEngine.AST_DERIVED,
            )
        elif isinstance(node, ast.Call):
            _index_orm_call(results, node, path)
    return results


def _index_lexical(path: str, content: str) -> list[tuple[str, SymbolOccurrence]]:
    results: list[tuple[str, SymbolOccurrence]] = []
    for lineno, line in enumerate(content.splitlines(), start=1):
        for match in _TOKEN.finditer(line):
            _add(results, match.group(0), path, lineno, lineno, MatchEngine.LEXICAL)
    return results


def build_symbol_index(files: Mapping[str, str]) -> SymbolIndex:
    collected: dict[str, list[SymbolOccurrence]] = {}
    files_indexed = 0
    files_skipped = 0
    truncated = False
    for path in sorted(files):
        if files_indexed >= MAX_FILES:
            files_skipped += 1
            truncated = True
            continue
        content = files[path]
        if len(content.encode("utf-8")) > MAX_BYTES:
            files_skipped += 1
            truncated = True
            continue
        files_indexed += 1
        if path.endswith(".py"):
            occurrences = _index_python(path, content)
        else:
            occurrences = _index_lexical(path, content)
        if len(occurrences) >= MAX_SYMBOLS_PER_FILE:
            truncated = True
        for symbol, occurrence in occurrences:
            collected.setdefault(symbol, []).append(occurrence)
    entries: dict[str, tuple[SymbolOccurrence, ...]] = {}
    for symbol in sorted(collected):
        unique = sorted(
            set(collected[symbol]),
            key=lambda occ: (occ.path, occ.line_start, occ.line_end, occ.match_engine.value),
        )
        entries[symbol] = tuple(unique)
    return SymbolIndex(
        entries=entries,
        files_indexed=files_indexed,
        files_skipped=files_skipped,
        truncated=truncated,
    )
