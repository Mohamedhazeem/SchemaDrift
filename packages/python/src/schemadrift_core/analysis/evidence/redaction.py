"""Versioned secret/PII redaction for untrusted text (T100, FR-006).

Redacts likely secrets and PII (email addresses, phone numbers, government and
payment identifiers) from source/query snippets before model submission,
persistence, or tracing. The ruleset and its categories are versioned so a
redaction decision is reproducible and auditable. Redaction is deterministic and
pure: the same input and ruleset version always yield the same output. When
redaction removes text that would otherwise match, callers MUST surface a
limitation rather than treating the absence of a match as evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

REDACTION_PLACEHOLDER = "[REDACTED:{category}]"


class RedactionCategory(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    GOV_ID = "gov_id"
    PAYMENT = "payment"


class RedactionState(StrEnum):
    NOT_REQUIRED = "not_required"
    REDACTED = "redacted"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


_DEFAULT_PATTERNS: dict[str, str] = {
    RedactionCategory.EMAIL.value: r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    RedactionCategory.GOV_ID.value: r"\b\d{3}-\d{2}-\d{4}\b",
    RedactionCategory.PAYMENT.value: r"\b(?:\d[ -]?){13,19}\b",
    RedactionCategory.PHONE.value: r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)",
}


@dataclass(frozen=True, slots=True)
class RedactionRuleset:
    version: str
    patterns: dict[str, str] = field(default_factory=lambda: dict(_DEFAULT_PATTERNS))

    def compiled(self) -> dict[str, re.Pattern[str]]:
        return {category: re.compile(pattern) for category, pattern in self.patterns.items()}


DEFAULT_RULESET = RedactionRuleset(version="1.0.0")


@dataclass(frozen=True, slots=True)
class RedactionResult:
    text: str
    categories: tuple[str, ...]
    count: int

    @property
    def redacted(self) -> bool:
        return self.count > 0

    @property
    def state(self) -> RedactionState:
        return RedactionState.REDACTED if self.redacted else RedactionState.NOT_REQUIRED


def redact_text(text: str, *, ruleset: RedactionRuleset = DEFAULT_RULESET) -> RedactionResult:
    """Return ``text`` with secrets/PII replaced by category placeholders."""
    if not text:
        return RedactionResult(text=text, categories=(), count=0)
    redacted = text
    categories: list[str] = []
    total = 0
    for category, pattern in ruleset.compiled().items():
        placeholder = REDACTION_PLACEHOLDER.format(category=category)
        redacted, replacements = pattern.subn(placeholder, redacted)
        if replacements:
            categories.append(category)
            total += replacements
    return RedactionResult(
        text=redacted,
        categories=tuple(sorted(categories)),
        count=total,
    )


__all__ = [
    "DEFAULT_RULESET",
    "REDACTION_PLACEHOLDER",
    "RedactionCategory",
    "RedactionResult",
    "RedactionRuleset",
    "RedactionState",
    "redact_text",
]
