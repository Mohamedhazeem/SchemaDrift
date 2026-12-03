from __future__ import annotations

from dataclasses import dataclass

from schemadrift_core.analysis.parser.spans import SourceSpan
from schemadrift_core.analysis.parser.tokenizer import _SYMBOL, _WORD, _Token

_GATED_FEATURES: tuple[tuple[tuple[str, ...], int], ...] = (
    (("NULLS", "NOT", "DISTINCT"), 15),
    (("GENERATED", "ALWAYS", "AS"), 12),
    (("MERGE",), 15),
)

_MODIFIERS = frozenset({"TEMP", "TEMPORARY", "UNLOGGED"})
_CREATE_PREFIX = frozenset({"OR", "REPLACE", "GLOBAL", "LOCAL"})


@dataclass(frozen=True, slots=True)
class _Classification:
    kind: str
    identifiers: tuple[str, ...]
    dependencies: tuple[str, ...]
    warnings: tuple[str, ...]
    unsupported_span: SourceSpan | None
    reason: str


def _split_statements(tokens: list[_Token]) -> list[list[_Token]]:
    groups: list[list[_Token]] = []
    current: list[_Token] = []
    depth = 0
    for tok in tokens:
        if tok.kind == _SYMBOL and tok.value == "(":
            depth += 1
        elif tok.kind == _SYMBOL and tok.value == ")":
            depth = max(0, depth - 1)
        if tok.kind == _SYMBOL and tok.value == ";" and depth == 0:
            if current:
                groups.append(current)
                current = []
            continue
        current.append(tok)
    if current:
        groups.append(current)
    return groups


def _split_by_comma(tokens: list[_Token]) -> list[list[_Token]]:
    groups: list[list[_Token]] = []
    current: list[_Token] = []
    depth = 0
    for tok in tokens:
        if tok.kind == _SYMBOL and tok.value == "(":
            depth += 1
        elif tok.kind == _SYMBOL and tok.value == ")":
            depth = max(0, depth - 1)
        if tok.kind == _SYMBOL and tok.value == "," and depth == 0:
            groups.append(current)
            current = []
            continue
        current.append(tok)
    groups.append(current)
    return groups


def _span(tokens: list[_Token]) -> SourceSpan:
    first = tokens[0]
    last = tokens[-1]
    return SourceSpan(start=first.start, end=last.end, line=first.line, column=first.column)


def _kw(tokens: list[_Token], index: int) -> str:
    if 0 <= index < len(tokens) and tokens[index].kind == _WORD:
        return tokens[index].value.upper()
    return ""


def _parse_name(tokens: list[_Token], index: int) -> tuple[str | None, int]:
    if index >= len(tokens) or tokens[index].kind != _WORD:
        return None, index
    name = tokens[index].value
    index += 1
    while (
        index + 1 < len(tokens)
        and tokens[index].kind == _SYMBOL
        and tokens[index].value == "."
        and tokens[index + 1].kind == _WORD
    ):
        name = f"{name}.{tokens[index + 1].value}"
        index += 2
    return name, index


def _skip_if_exists(tokens: list[_Token], index: int) -> int:
    if _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "EXISTS":
        return index + 2
    return index


def _version_gate(tokens: list[_Token], target_major: int) -> SourceSpan | None:
    upper = [tok.value.upper() if tok.kind == _WORD else "" for tok in tokens]
    for sequence, major in _GATED_FEATURES:
        if major <= target_major:
            continue
        width = len(sequence)
        for index in range(len(upper) - width + 1):
            if tuple(upper[index : index + width]) == sequence:
                first = tokens[index]
                last = tokens[index + width - 1]
                return SourceSpan(
                    start=first.start, end=last.end, line=first.line, column=first.column
                )
    return None


def _unclassifiable(tokens: list[_Token]) -> _Classification:
    return _Classification(
        kind="UNKNOWN",
        identifiers=(),
        dependencies=(),
        warnings=("unclassifiable_statement",),
        unsupported_span=_span(tokens),
        reason="unclassifiable_statement",
    )


def _classify(tokens: list[_Token], target_major: int) -> _Classification:
    gate = _version_gate(tokens, target_major)
    if gate is not None:
        return _Classification(
            kind="UNKNOWN",
            identifiers=(),
            dependencies=(),
            warnings=("feature_newer_than_target",),
            unsupported_span=gate,
            reason="feature_newer_than_target",
        )
    head = _kw(tokens, 0)
    if head == "DROP":
        return _classify_drop(tokens)
    if head == "ALTER":
        return _classify_alter(tokens)
    if head == "CREATE":
        return _classify_create(tokens)
    return _unclassifiable(tokens)


def _classify_drop(tokens: list[_Token]) -> _Classification:
    if _kw(tokens, 1) != "TABLE":
        return _unclassifiable(tokens)
    index = _skip_if_exists(tokens, 2)
    name, _ = _parse_name(tokens, index)
    if name is None:
        return _unclassifiable(tokens)
    return _Classification(
        kind="DROP TABLE",
        identifiers=(name,),
        dependencies=(name,),
        warnings=(),
        unsupported_span=None,
        reason="",
    )


def _classify_alter(tokens: list[_Token]) -> _Classification:
    if _kw(tokens, 1) != "TABLE":
        return _unclassifiable(tokens)
    index = _skip_if_exists(tokens, 2)
    if _kw(tokens, index) == "ONLY":
        index += 1
    table, index = _parse_name(tokens, index)
    if table is None:
        return _unclassifiable(tokens)
    identifiers: list[str] = []
    dependencies: list[str] = [table]
    warnings: list[str] = []
    kinds: list[str] = []
    for group in _split_by_comma(tokens[index:]):
        if not group:
            continue
        action = _classify_action(group, table)
        if action is None:
            return _unclassifiable(tokens)
        kinds.append(action.kind)
        identifiers.extend(action.identifiers)
        dependencies.extend(action.dependencies)
        warnings.extend(action.warnings)
    if not kinds:
        return _unclassifiable(tokens)
    return _Classification(
        kind=kinds[0],
        identifiers=tuple(identifiers),
        dependencies=tuple(dict.fromkeys(dependencies)),
        warnings=tuple(warnings),
        unsupported_span=None,
        reason="",
    )


def _classify_action(tokens: list[_Token], table: str) -> _Classification | None:
    head = _kw(tokens, 0)
    if head == "DROP" and _kw(tokens, 1) == "COLUMN":
        index = _skip_if_exists(tokens, 2)
        column, _ = _parse_name(tokens, index)
        ident = f"{table}.{column}" if column else table
        return _make("DROP COLUMN", ident, (table,))
    if head == "ADD" and _kw(tokens, 1) == "COLUMN":
        index = 2
        if _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "NOT":
            index += 3
        elif _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "EXISTS":
            index += 2
        column, _ = _parse_name(tokens, index)
        ident = f"{table}.{column}" if column else table
        return _make("ADD COLUMN", ident, (table,))
    if head == "ALTER" and _kw(tokens, 1) == "COLUMN":
        column, index = _parse_name(tokens, 2)
        ident = f"{table}.{column}" if column else table
        nxt = _kw(tokens, index)
        if nxt == "TYPE":
            return _make("ALTER COLUMN TYPE", ident, (table,))
        if nxt == "SET" and _kw(tokens, index + 1) == "NOT" and _kw(tokens, index + 2) == "NULL":
            return _make("SET NOT NULL", ident, (table,))
        if nxt == "DROP" and _kw(tokens, index + 1) == "NOT" and _kw(tokens, index + 2) == "NULL":
            return _make("DROP NOT NULL", ident, (table,))
        return None
    if head == "RENAME":
        return _classify_rename(tokens, table)
    if head == "ADD" and _kw(tokens, 1) == "CONSTRAINT":
        name, index = _parse_name(tokens, 2)
        ident = f"{table}.{name}" if name else table
        dependencies = [table]
        for position in range(index, len(tokens)):
            if _kw(tokens, position) == "REFERENCES":
                ref, _ = _parse_name(tokens, position + 1)
                if ref:
                    dependencies.append(ref)
                break
        return _Classification(
            kind="ADD CONSTRAINT",
            identifiers=(ident,),
            dependencies=tuple(dict.fromkeys(dependencies)),
            warnings=(),
            unsupported_span=None,
            reason="",
        )
    return None


def _classify_rename(tokens: list[_Token], table: str) -> _Classification | None:
    if _kw(tokens, 1) == "COLUMN":
        old, index = _parse_name(tokens, 2)
        if _kw(tokens, index) == "TO":
            index += 1
        new, _ = _parse_name(tokens, index)
        identifiers: list[str] = []
        if old:
            identifiers.append(f"{table}.{old}")
        if new:
            identifiers.append(new)
        return _Classification(
            kind="RENAME",
            identifiers=tuple(identifiers),
            dependencies=(table,),
            warnings=(),
            unsupported_span=None,
            reason="",
        )
    if _kw(tokens, 1) == "TO":
        new, _ = _parse_name(tokens, 2)
        identifiers = [table]
        if new:
            identifiers.append(new)
        return _Classification(
            kind="RENAME",
            identifiers=tuple(identifiers),
            dependencies=(table,),
            warnings=(),
            unsupported_span=None,
            reason="",
        )
    return None


def _make(kind: str, ident: str, dependencies: tuple[str, ...]) -> _Classification:
    return _Classification(
        kind=kind,
        identifiers=(ident,),
        dependencies=dependencies,
        warnings=(),
        unsupported_span=None,
        reason="",
    )


def _classify_create(tokens: list[_Token]) -> _Classification:
    index = 1
    while _kw(tokens, index) in _CREATE_PREFIX:
        index += 1
    if _kw(tokens, index) == "UNIQUE":
        index += 1
    while _kw(tokens, index) in _MODIFIERS:
        index += 1
    head = _kw(tokens, index)
    if head == "TABLE":
        return _create_table(tokens, index + 1)
    if head == "INDEX":
        return _create_index(tokens, index + 1)
    return _unclassifiable(tokens)


def _create_table(tokens: list[_Token], index: int) -> _Classification:
    if _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "NOT":
        index += 3
    elif _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "EXISTS":
        index += 2
    name, index = _parse_name(tokens, index)
    if name is None:
        return _unclassifiable(tokens)
    dependencies: list[str] = []
    for position in range(index, len(tokens)):
        if _kw(tokens, position) == "REFERENCES":
            ref, _ = _parse_name(tokens, position + 1)
            if ref:
                dependencies.append(ref)
    return _Classification(
        kind="CREATE TABLE",
        identifiers=(name,),
        dependencies=tuple(dict.fromkeys(dependencies)),
        warnings=(),
        unsupported_span=None,
        reason="",
    )


def _create_index(tokens: list[_Token], index: int) -> _Classification:
    concurrently = False
    if _kw(tokens, index) == "CONCURRENTLY":
        concurrently = True
        index += 1
    if _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "NOT":
        index += 3
    elif _kw(tokens, index) == "IF" and _kw(tokens, index + 1) == "EXISTS":
        index += 2
    name, index = _parse_name(tokens, index)
    if name is None:
        return _unclassifiable(tokens)
    dependencies: list[str] = []
    if _kw(tokens, index) == "ON":
        index += 1
        if _kw(tokens, index) == "ONLY":
            index += 1
        table, _ = _parse_name(tokens, index)
        if table:
            dependencies.append(table)
    identifiers: list[str] = [name]
    if dependencies:
        identifiers.append(dependencies[0])
    kind = "CREATE INDEX CONCURRENTLY" if concurrently else "CREATE INDEX"
    return _Classification(
        kind=kind,
        identifiers=tuple(identifiers),
        dependencies=tuple(dependencies),
        warnings=(),
        unsupported_span=None,
        reason="",
    )


__all__ = [
    "_Classification",
    "_classify",
    "_span",
    "_split_by_comma",
    "_split_statements",
]
