from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from schemadrift_core.analysis.evidence.envelope import build_envelope
from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity

_TENANT = UUID("0197f3b2-0000-4000-8000-000000000001")
_ANALYSIS = UUID("0197f3b2-0000-4000-8000-000000000002")
_CREATED = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def _evidence(
    excerpt: str | None,
    *,
    validity: EvidenceValidity = EvidenceValidity.VALID,
    observed_at: datetime = _CREATED,
) -> Evidence:
    return Evidence(
        tenant_id=_TENANT,
        id=uuid4(),
        analysis_id=_ANALYSIS,
        evidence_type=EvidenceType.CATALOG,
        source_ref={"kind": "database"},
        observed_at=observed_at,
        source_version="18.7",
        content_hash=b"hash",
        redacted_excerpt=excerpt,
        structured_value={},
        validity=validity,
        created_at=_CREATED,
    )


def test_envelope_redacts_excerpts() -> None:
    item = _evidence("contact bob@example.com")
    envelope = build_envelope([item])

    assert len(envelope.items) == 1
    assert "bob@example.com" not in envelope.items[0].redacted_excerpt
    assert envelope.items[0].evidence_id == str(item.id)


def test_envelope_bounds_item_count() -> None:
    items = [_evidence(f"row {i}") for i in range(10)]
    envelope = build_envelope(items, max_items=3)

    assert len(envelope.items) == 3
    assert envelope.truncated is True


def test_envelope_bounds_total_chars() -> None:
    items = [_evidence("x" * 100), _evidence("y" * 100)]
    envelope = build_envelope(items, max_chars=50)

    assert envelope.total_chars <= 50
    assert any(item.truncated for item in envelope.items)


def test_envelope_orders_valid_before_stale() -> None:
    stale = _evidence("stale", validity=EvidenceValidity.STALE)
    valid = _evidence("valid", validity=EvidenceValidity.VALID)
    envelope = build_envelope([stale, valid])

    assert envelope.items[0].evidence_id == str(valid.id)


def test_envelope_rejects_non_positive_budget() -> None:
    with pytest.raises(ValueError):
        build_envelope([_evidence("a")], max_items=0)


def test_envelope_is_deterministic() -> None:
    items = [_evidence("a"), _evidence("b")]
    first = build_envelope(items)
    second = build_envelope(items)

    assert [i.evidence_id for i in first.items] == [i.evidence_id for i in second.items]
    assert first.total_chars == second.total_chars
