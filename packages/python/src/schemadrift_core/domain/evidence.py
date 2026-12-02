from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

_ZERO = timedelta(0)


class EvidenceType(StrEnum):
    MIGRATION_AST = "migration_ast"
    CATALOG = "catalog"
    QUERY_STAT = "query_stat"
    ACTIVITY_SNAPSHOT = "activity_snapshot"
    REPOSITORY_REFERENCE = "repository_reference"
    RUNBOOK = "runbook"
    SANDBOX_PLAN = "sandbox_plan"
    RULE_CALCULATION = "rule_calculation"


class EvidenceValidity(StrEnum):
    VALID = "valid"
    PARTIAL = "partial"
    STALE = "stale"
    CONFLICTED = "conflicted"
    INVALID = "invalid"


def _require_utc(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) != _ZERO:
        raise ValueError(f"{field} must be timezone-aware UTC")


@dataclass(frozen=True, slots=True)
class Evidence:
    tenant_id: UUID
    id: UUID
    analysis_id: UUID
    evidence_type: EvidenceType
    source_ref: Mapping[str, Any]
    observed_at: datetime
    source_version: str | None
    content_hash: bytes
    redacted_excerpt: str | None
    structured_value: Mapping[str, Any]
    validity: EvidenceValidity
    created_at: datetime

    def __post_init__(self) -> None:
        _require_utc(self.observed_at, "observed_at")
        _require_utc(self.created_at, "created_at")
        if not self.content_hash:
            raise ValueError("content_hash must be non-empty")


__all__ = [
    "Evidence",
    "EvidenceType",
    "EvidenceValidity",
]
