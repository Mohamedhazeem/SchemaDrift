"""Bounded, redacted evidence envelope for model input (T117, FR-018).

Selects a bounded set of the most relevant evidence records, redacts secrets/PII
from their excerpts, and carries only typed evidence identifiers plus provenance.
The model receives this envelope instead of raw evidence and can reference items
only by their typed ``evidence_id``; it cannot fabricate evidence. Selection and
truncation are deterministic so the same inputs yield the same envelope.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from schemadrift_core.analysis.evidence.redaction import (
    DEFAULT_RULESET,
    RedactionRuleset,
    redact_text,
)
from schemadrift_core.domain.evidence import Evidence, EvidenceValidity

_DEFAULT_MAX_ITEMS = 20
_DEFAULT_MAX_CHARS = 8_000

_VALIDITY_ORDER = {
    EvidenceValidity.VALID: 0,
    EvidenceValidity.PARTIAL: 1,
    EvidenceValidity.STALE: 2,
    EvidenceValidity.CONFLICTED: 3,
    EvidenceValidity.INVALID: 4,
}


@dataclass(frozen=True, slots=True)
class EnvelopeItem:
    evidence_id: str
    evidence_type: str
    source_ref: dict[str, Any]
    observed_at: datetime
    redacted_excerpt: str | None
    truncated: bool


@dataclass(frozen=True, slots=True)
class EvidenceEnvelope:
    items: tuple[EnvelopeItem, ...]
    truncated: bool
    total_chars: int


def _sort_key(evidence: Evidence) -> tuple[int, float, str]:
    validity = _VALIDITY_ORDER.get(evidence.validity, 99)
    return (validity, -evidence.observed_at.timestamp(), str(evidence.id))


def build_envelope(
    evidence: Sequence[Evidence],
    *,
    max_items: int = _DEFAULT_MAX_ITEMS,
    max_chars: int = _DEFAULT_MAX_CHARS,
    ruleset: RedactionRuleset = DEFAULT_RULESET,
) -> EvidenceEnvelope:
    """Return a bounded, redacted envelope carrying typed evidence ids only."""
    if max_items <= 0 or max_chars <= 0:
        raise ValueError("max_items and max_chars must be positive")
    ordered = sorted(evidence, key=_sort_key)
    items: list[EnvelopeItem] = []
    total = 0
    truncated = len(ordered) > max_items
    for item in ordered[:max_items]:
        excerpt = item.redacted_excerpt
        excerpt_truncated = False
        if excerpt is not None:
            redacted = redact_text(excerpt, ruleset=ruleset)
            excerpt = redacted.text
            remaining = max_chars - total
            if len(excerpt) > remaining:
                excerpt = excerpt[:remaining]
                excerpt_truncated = True
            total += len(excerpt)
        items.append(
            EnvelopeItem(
                evidence_id=str(item.id),
                evidence_type=item.evidence_type.value,
                source_ref=dict(item.source_ref),
                observed_at=item.observed_at,
                redacted_excerpt=excerpt,
                truncated=excerpt_truncated,
            )
        )
    return EvidenceEnvelope(items=tuple(items), truncated=truncated, total_chars=total)


__all__ = [
    "EnvelopeItem",
    "EvidenceEnvelope",
    "build_envelope",
]
