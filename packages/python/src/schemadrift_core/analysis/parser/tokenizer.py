from __future__ import annotations

import re
from dataclasses import dataclass

_WORD = "word"
_NUMBER = "number"
_STRING = "string"
_SYMBOL = "symbol"

_DOLLAR_RE = re.compile(r"\$[A-Za-z_0-9]*\$")


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    value: str
    start: int
    end: int
    line: int
    column: int


class _LexError(ValueError):
    def __init__(self, message: str, line: int, column: int, start: int, end: int) -> None:
        super().__init__(message)
        self.message = message
        self.line = line
        self.column = column
        self.start = start
        self.end = end


def _tokenize(sql: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    n = len(sql)
    line = 1
    col = 1
    while i < n:
        ch = sql[i]
        if ch in " \t\r":
            i += 1
            col += 1
            continue
        if ch == "\n":
            i += 1
            line += 1
            col = 1
            continue
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            i += 2
            col += 2
            while i < n and sql[i] != "\n":
                i += 1
                col += 1
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            start_line, start_col, start_pos = line, col, i
            i += 2
            col += 2
            closed = False
            while i < n:
                if sql[i] == "*" and i + 1 < n and sql[i + 1] == "/":
                    i += 2
                    col += 2
                    closed = True
                    break
                if sql[i] == "\n":
                    i += 1
                    line += 1
                    col = 1
                else:
                    i += 1
                    col += 1
            if not closed:
                raise _LexError("unterminated block comment", start_line, start_col, start_pos, i)
            continue
        start = i
        start_line = line
        start_col = col
        if ch == "'":
            i, col, line, closed = _scan_quoted(sql, i, col, line, "'")
            if not closed:
                raise _LexError("unterminated string literal", start_line, start_col, start, i)
            tokens.append(_Token(_STRING, sql[start + 1 : i - 1], start, i, start_line, start_col))
            continue
        if ch == '"':
            i, col, line, closed = _scan_quoted(sql, i, col, line, '"')
            if not closed:
                raise _LexError("unterminated quoted identifier", start_line, start_col, start, i)
            tokens.append(_Token(_WORD, sql[start + 1 : i - 1], start, i, start_line, start_col))
            continue
        if ch == "$":
            match = _DOLLAR_RE.match(sql, i)
            if match is not None:
                tag = match.group(0)
                close = sql.find(tag, match.end())
                if close == -1:
                    raise _LexError(
                        "unterminated dollar-quoted string", start_line, start_col, start, n
                    )
                end_pos = close + len(tag)
                line, col = _advance(sql, i, end_pos, line, col)
                i = end_pos
                tokens.append(_Token(_STRING, sql[start:end_pos], start, i, start_line, start_col))
                continue
        if ch.isalpha() or ch == "_":
            i += 1
            col += 1
            while i < n and (sql[i].isalnum() or sql[i] in "_$"):
                i += 1
                col += 1
            tokens.append(_Token(_WORD, sql[start:i], start, i, start_line, start_col))
            continue
        if ch.isdigit():
            i += 1
            col += 1
            while i < n and (sql[i].isdigit() or sql[i] == "."):
                i += 1
                col += 1
            tokens.append(_Token(_NUMBER, sql[start:i], start, i, start_line, start_col))
            continue
        i += 1
        col += 1
        tokens.append(_Token(_SYMBOL, ch, start, i, start_line, start_col))
    return tokens


def _scan_quoted(sql: str, i: int, col: int, line: int, quote: str) -> tuple[int, int, int, bool]:
    n = len(sql)
    i += 1
    col += 1
    while i < n:
        c = sql[i]
        if c == quote:
            if i + 1 < n and sql[i + 1] == quote:
                i += 2
                col += 2
                continue
            return i + 1, col + 1, line, True
        if c == "\n":
            i += 1
            line += 1
            col = 1
            continue
        i += 1
        col += 1
    return i, col, line, False


def _advance(sql: str, start: int, end: int, line: int, col: int) -> tuple[int, int]:
    segment = sql[start:end]
    newlines = segment.count("\n")
    if newlines:
        return line + newlines, len(segment) - segment.rfind("\n")
    return line, col + len(segment)


__all__ = [
    "_LexError",
    "_NUMBER",
    "_STRING",
    "_SYMBOL",
    "_Token",
    "_WORD",
    "_advance",
    "_scan_quoted",
    "_tokenize",
]
