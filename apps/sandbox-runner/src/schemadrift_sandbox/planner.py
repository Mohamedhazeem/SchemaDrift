"""Deterministic candidate-plan generator (T067, FR-030/037).

The planner turns a :class:`MigrationProposal` into a typed
:class:`CandidatePlan` that the sandbox runner can apply and explain. It is a
pure, deterministic function: no model, no network, no clock, no randomness.
Each :class:`ProposalStage` becomes a :class:`CandidateStatement` whose ``raw``
bytes are a canonical JSON serialization of the stage's typed content, never
synthesized executable SQL. Statement bytes and query identifiers are stable
across runs so an approval bound to the plan hash stays valid.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from schemadrift_core.analysis.proposal import MigrationProposal, ProposalStage
from schemadrift_sandbox.runner import ResourceLimits

_SQL_KEYWORDS = frozenset(
    {
        "alter",
        "comment",
        "create",
        "delete",
        "drop",
        "execute",
        "explain",
        "grant",
        "insert",
        "merge",
        "revoke",
        "select",
        "truncate",
        "update",
    }
)
_SQL_MARKERS = ("--", "/*", "*/")
_WORD = re.compile(r"[a-z_]+")


@dataclass(frozen=True, slots=True)
class CandidateStatement:
    query_id: str
    node_type: str
    raw: bytes
    source_span: Mapping[str, Any] | None


@dataclass(frozen=True, slots=True)
class CandidatePlan:
    plan_id: str
    statements: tuple[CandidateStatement, ...]
    fixture_id: str
    postgres_image_digest: str
    resource_limits: ResourceLimits
    coverage: Mapping[str, Any]


def _stage_bytes(stage: ProposalStage) -> bytes:
    payload = {
        "order": stage.order,
        "name": stage.name,
        "description": stage.description,
        "compatibility": list(stage.compatibility),
        "validation": list(stage.validation),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def _query_id(stage: ProposalStage, raw: bytes) -> str:
    digest = hashlib.sha256()
    digest.update(stage.name.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(str(stage.order).encode("ascii"))
    digest.update(b"\x00")
    digest.update(raw)
    return digest.hexdigest()[:16]


def _plan_id(fixture_id: str, postgres_image_digest: str, query_ids: tuple[str, ...]) -> str:
    digest = hashlib.sha256()
    digest.update(fixture_id.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(postgres_image_digest.encode("utf-8"))
    for query_id in query_ids:
        digest.update(b"\x00")
        digest.update(query_id.encode("ascii"))
    return digest.hexdigest()[:16]


def _contains_sql(text: str) -> bool:
    if any(marker in text for marker in _SQL_MARKERS):
        return True
    return bool(set(_WORD.findall(text.lower())) & _SQL_KEYWORDS)


def _unknown_stages(stages: tuple[ProposalStage, ...]) -> tuple[str, ...]:
    return tuple(
        stage.name
        for stage in stages
        if not stage.description or not stage.compatibility or not stage.validation
    )


def generate_candidate_plan(
    proposal: MigrationProposal,
    *,
    fixture_id: str,
    postgres_image_digest: str,
    resource_limits: ResourceLimits,
) -> CandidatePlan:
    statements: list[CandidateStatement] = []
    for stage in proposal.stages:
        raw = _stage_bytes(stage)
        statements.append(
            CandidateStatement(
                query_id=_query_id(stage, raw),
                node_type=stage.name,
                raw=raw,
                source_span=None,
            )
        )
    query_ids = tuple(statement.query_id for statement in statements)
    coverage: dict[str, Any] = {
        "stage_count": len(statements),
        "unknown_stages": _unknown_stages(proposal.stages),
        "rollback_note_sql_flagged": _contains_sql(proposal.rollback_note),
    }
    return CandidatePlan(
        plan_id=_plan_id(fixture_id, postgres_image_digest, query_ids),
        statements=tuple(statements),
        fixture_id=fixture_id,
        postgres_image_digest=postgres_image_digest,
        resource_limits=resource_limits,
        coverage=coverage,
    )


__all__ = [
    "CandidatePlan",
    "CandidateStatement",
    "generate_candidate_plan",
]
