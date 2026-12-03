from __future__ import annotations

import random

import pytest

from schemadrift_mcp.auth.scope import (
    ScopeError,
    quote_identifier,
    require_allowed_identifier,
    require_allowed_object,
)

_ITERATIONS = 200
_ALLOWED_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
_SAFE_IDENTS = ("orders", "customers", "users", "a", "b", "c", "t1", "x_y", "Z9", "data")
_OBJECTS = ("public.orders", "app.users", "public.t", "x")
_INJECTION = ("'", '"', ";", ".", " ", "-", "\u00e9", "\n", "\t", "(", ")", "\\", "/", "*")
_ALPHABET = "abcXYZ019_';\" .\u00e9\n\t()/\\*"


def _random_value(rng: random.Random) -> str:
    return "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, 12)))


def _is_valid_identifier(value: str) -> bool:
    return bool(value) and not value[0].isdigit() and all(ch in _ALLOWED_CHARS for ch in value)


def test_identifier_allowlist_invariants(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            value = _random_value(rng)
            allowed = frozenset(rng.sample(_SAFE_IDENTS, k=rng.randint(0, len(_SAFE_IDENTS))))
            allowed = allowed | {value}
            try:
                result = require_allowed_identifier(value, allowed, "relation")
            except ScopeError:
                assert not _is_valid_identifier(value)
            else:
                assert _is_valid_identifier(value)
                assert result == value


def test_valid_identifier_not_in_allowlist_rejected(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            value = rng.choice(_SAFE_IDENTS)
            allowed = frozenset(ident for ident in _SAFE_IDENTS if ident != value)
            with pytest.raises(ScopeError):
                require_allowed_identifier(value, allowed, "relation")


def test_injection_payloads_rejected_even_if_allowlisted(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            payload = rng.choice(_INJECTION) + rng.choice(_SAFE_IDENTS) + rng.choice(_INJECTION)
            allowed = frozenset({payload, "orders"})
            with pytest.raises(ScopeError):
                require_allowed_identifier(payload, allowed, "relation")


def test_quote_identifier_is_injection_safe(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            value = _random_value(rng)
            quoted = quote_identifier(value)
            assert quoted == '"' + value.replace('"', '""') + '"'
            assert quoted.startswith('"')
            assert quoted.endswith('"')


def test_object_allowlist_invariants(seeds: tuple[int, ...]) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            allowed = frozenset(rng.sample(_OBJECTS, k=rng.randint(0, len(_OBJECTS))))
            value = rng.choice(_OBJECTS + ("public.evil", "drop table", ""))
            try:
                result = require_allowed_object(value, allowed)
            except ScopeError:
                assert value not in allowed
            else:
                assert value in allowed
                assert result == value


def test_identifier_is_deterministic(seeds: tuple[int, ...]) -> None:
    allowed = frozenset(_SAFE_IDENTS)
    for seed in seeds:
        rng_a = random.Random(seed)
        values = [_random_value(rng_a) for _ in range(50)]
        rng_b = random.Random(seed)
        assert values == [_random_value(rng_b) for _ in range(50)]
        for value in values:
            outcomes: list[tuple[str, str | None]] = []
            for _ in range(2):
                try:
                    outcomes.append(("ok", require_allowed_identifier(value, allowed, "relation")))
                except ScopeError:
                    outcomes.append(("err", None))
            assert outcomes[0] == outcomes[1]
