from __future__ import annotations

from psycopg import sql

_IDENTIFIER_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")


class ScopeError(PermissionError):
    pass


def require_allowed_identifier(value: str, allowed: frozenset[str], label: str) -> str:
    if not value or value[0].isdigit() or any(ch not in _IDENTIFIER_CHARS for ch in value):
        raise ScopeError(f"invalid {label}: {value!r}")
    if value not in allowed:
        raise ScopeError(f"disallowed {label}: {value!r}")
    return value


def quote_identifier(value: str) -> str:
    return sql.Identifier(value).as_string(None)


def require_allowed_object(obj: str, allowed: frozenset[str]) -> str:
    if obj not in allowed:
        raise ScopeError(f"disallowed object: {obj!r}")
    return obj


__all__ = [
    "ScopeError",
    "quote_identifier",
    "require_allowed_identifier",
    "require_allowed_object",
]
