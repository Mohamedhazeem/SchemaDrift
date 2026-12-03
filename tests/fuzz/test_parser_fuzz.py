from __future__ import annotations

import random

from schemadrift_core.analysis.parser.adapter import (
    PARSER_VERSION,
    ParseOutcome,
    parse_migration,
    to_parse_result,
)
from schemadrift_core.analysis.parser.guard import ParseStatus, SafetyClaim

_TARGET_MAJOR = 18
_ITERATIONS = 200

_WORDS = ("foo", "bar", "baz", "qux", "alpha", "beta", "gamma", "delta", "x", "y", "z")
_SYMBOLS = ("(", ")", ",", ";", ".", "=", "+", "*", "@", "#", "%", "&", "|", "!", "?", ":")
_GAP = (" ", " ", "\t", "\n", "\r\n")
_QUOTES = ("'", '"')

_DDL_HEADS = (
    "DROP",
    "ALTER",
    "CREATE",
    "TABLE",
    "INDEX",
    "COLUMN",
    "ADD",
    "RENAME",
    "CONSTRAINT",
    "REFERENCES",
    "IF",
    "NOT",
    "EXISTS",
    "NULL",
    "ONLY",
    "CONCURRENTLY",
    "UNIQUE",
)
_DDL_SYMBOLS = ("(", ")", ",", ";", ".", "=", "-", "/", "*", "'", '"')


def _random_garbage(rng: random.Random) -> str:
    parts: list[str] = []
    for _ in range(rng.randint(0, 24)):
        pick = rng.random()
        if pick < 0.55:
            parts.append(rng.choice(_WORDS))
        elif pick < 0.85:
            parts.append(rng.choice(_SYMBOLS))
        elif pick < 0.95:
            parts.append(rng.choice(_GAP))
        else:
            parts.append(rng.choice(_QUOTES))
        if rng.random() < 0.4:
            parts.append(rng.choice(_GAP))
    return "".join(parts)


def _random_ddl_garbage(rng: random.Random) -> str:
    parts: list[str] = [rng.choice(_DDL_HEADS)]
    for _ in range(rng.randint(0, 16)):
        pick = rng.random()
        if pick < 0.5:
            parts.append(rng.choice(_DDL_HEADS))
        elif pick < 0.85:
            parts.append(rng.choice(_DDL_SYMBOLS))
        else:
            parts.append(rng.choice(_GAP))
        if rng.random() < 0.5:
            parts.append(" ")
    return "".join(parts)


def _assert_span_well_formed(outcome: ParseOutcome) -> None:
    for statement in outcome.statements:
        assert statement.span.start <= statement.span.end
        assert statement.span.line >= 1
        assert statement.span.column >= 1
        assert isinstance(statement.kind, str)
        assert all(isinstance(ident, str) for ident in statement.identifiers)


def test_parser_never_raises_on_garbage(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            sql = _random_garbage(rng)
            outcome = parse_migration(sql, target_major=_TARGET_MAJOR)
            assert isinstance(outcome, ParseOutcome)
            assert outcome.parser_version == PARSER_VERSION
            if not sql.strip():
                assert outcome.status is ParseStatus.COMPLETE
                assert outcome.statements == ()
            else:
                assert outcome.status in (ParseStatus.UNSUPPORTED, ParseStatus.INVALID)
                assert outcome.status is not ParseStatus.COMPLETE
            assert to_parse_result(outcome).safety_claim is not SafetyClaim.SAFE
            _assert_span_well_formed(outcome)


def test_parser_never_raises_on_near_ddl_garbage(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            sql = _random_ddl_garbage(rng)
            outcome = parse_migration(sql, target_major=_TARGET_MAJOR)
            assert isinstance(outcome, ParseOutcome)
            assert isinstance(outcome.status, ParseStatus)
            assert outcome.parser_version == PARSER_VERSION
            assert to_parse_result(outcome).safety_claim is not SafetyClaim.SAFE
            _assert_span_well_formed(outcome)


def test_parser_is_deterministic(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng_a = random.Random(seed)
        generated = [_random_garbage(rng_a) for _ in range(50)]
        rng_b = random.Random(seed)
        assert generated == [_random_garbage(rng_b) for _ in range(50)]
        for sql in generated:
            first = parse_migration(sql, target_major=_TARGET_MAJOR)
            second = parse_migration(sql, target_major=_TARGET_MAJOR)
            assert first == second
            assert first.status is second.status
