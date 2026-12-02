"""Deterministic failure classification for agent tool actions (FR-021).

Maps a :class:`FailureCategory` to a :class:`FailureClass` that decides whether an
action failed transiently (retryable) or terminally (must not be retried). The
classification is pure and deterministic; it never calls a model or external
service. ``UNKNOWN`` fails closed: it is terminal and non-retryable so an
unclassified error can never be silently retried.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "FailureCategory",
    "FailureClass",
    "classify_failure",
]


class FailureCategory(StrEnum):
    AUTHORIZATION = "AUTHORIZATION"
    POLICY = "POLICY"
    VALIDATION = "VALIDATION"
    UNSUPPORTED_SYNTAX = "UNSUPPORTED_SYNTAX"
    TIMEOUT = "TIMEOUT"
    CONNECTION = "CONNECTION"
    TRANSIENT_SERVER = "TRANSIENT_SERVER"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"
    INCOMPLETE_PAGINATION = "INCOMPLETE_PAGINATION"
    SCHEMA_VALIDATION = "SCHEMA_VALIDATION"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class FailureClass:
    category: FailureCategory
    retryable: bool
    terminal: bool


_TERMINAL_CATEGORIES = frozenset(
    {
        FailureCategory.AUTHORIZATION,
        FailureCategory.POLICY,
        FailureCategory.VALIDATION,
        FailureCategory.UNSUPPORTED_SYNTAX,
    }
)

_RETRYABLE_CATEGORIES = frozenset(
    {
        FailureCategory.TIMEOUT,
        FailureCategory.CONNECTION,
        FailureCategory.TRANSIENT_SERVER,
        FailureCategory.MALFORMED_RESPONSE,
        FailureCategory.INCOMPLETE_PAGINATION,
        FailureCategory.SCHEMA_VALIDATION,
    }
)


def classify_failure(category: FailureCategory) -> FailureClass:
    if category in _TERMINAL_CATEGORIES:
        return FailureClass(category=category, retryable=False, terminal=True)
    if category in _RETRYABLE_CATEGORIES:
        return FailureClass(category=category, retryable=True, terminal=False)
    return FailureClass(category=category, retryable=False, terminal=True)
