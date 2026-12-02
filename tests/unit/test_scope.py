from __future__ import annotations

import pytest

from schemadrift_mcp.auth.scope import (
    ScopeError,
    quote_identifier,
    require_allowed_identifier,
    require_allowed_object,
)


def test_scope_error_is_permission_error() -> None:
    assert issubclass(ScopeError, PermissionError)


def test_valid_allowlisted_identifier_passes() -> None:
    allowed = frozenset({"orders", "customers"})
    assert require_allowed_identifier("orders", allowed, "relation") == "orders"


@pytest.mark.parametrize(
    "payload",
    ["'; DROP TABLE", "a.b", "café", "", "1abc", 'a"b'],
)
def test_injection_payloads_rejected(payload: str) -> None:
    allowed = frozenset({payload, "orders"})
    with pytest.raises(ScopeError):
        require_allowed_identifier(payload, allowed, "relation")


def test_non_allowlisted_charset_valid_rejected() -> None:
    allowed = frozenset({"orders"})
    with pytest.raises(ScopeError):
        require_allowed_identifier("users", allowed, "relation")


def test_quote_identifier_produces_quoted_identifier() -> None:
    assert quote_identifier("orders") == '"orders"'


def test_quote_identifier_is_injection_safe() -> None:
    quoted = quote_identifier('x"; DROP TABLE users; --')
    assert quoted == '"x""; DROP TABLE users; --"'
    assert quoted.startswith('"')
    assert quoted.endswith('"')


def test_require_allowed_object_exact_match() -> None:
    allowed = frozenset({"public.orders", "app.customers"})
    assert require_allowed_object("public.orders", allowed) == "public.orders"


def test_require_allowed_object_rejects_non_member() -> None:
    allowed = frozenset({"public.orders"})
    with pytest.raises(ScopeError):
        require_allowed_object("public.users", allowed)
