from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from schemadrift_core.analysis.proposal import (
    MigrationProposal,
    PlanEnvironment,
    ProposalStage,
    RecoveryMode,
    compare_plans,
)
from schemadrift_mcp.registry.manifest import compute_description_hash
from schemadrift_sandbox.executor import Connection, execute_plan
from schemadrift_sandbox.planner import generate_candidate_plan
from schemadrift_sandbox.runner import ContainerBackend, ResourceLimits, SandboxSpec, run_sandbox

TOOL_NAME = "sandbox_plan"
TOOL_VERSION = "1.0.0"
TOOL_DESCRIPTION = (
    "Validate a candidate migration plan inside a disposable, resource-capped sandbox and "
    "return plain plan output with explicit coverage; never runs against the target."
)
TOOL_TIER = 2
TOOL_SCOPE = "sandbox:apply"
TOOL_TIMEOUT_SECONDS = 600.0
TOOL_OUTPUT_CAP_BYTES = 1_048_576
TOOL_RETRYABLE = "terminal"
TOOL_DESCRIPTION_HASH = compute_description_hash(TOOL_DESCRIPTION)

_POSTGRES_IMAGE_DIGEST = "sha256:0123456789abcdef"
_FIXTURE_ID = "synthetic_orders_fixture"
_ANALYZE_TOKEN = re.compile(r"\banalyze\b", re.IGNORECASE)
_SAFE_ROLLBACK_NOTE = "Recovery is a manual, reviewed action; nothing runs automatically."


class ToolInputRejected(RuntimeError):
    pass


class ToolAuthorizationFailure(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ToolContext:
    tenant_id: UUID
    analysis_id: UUID


class SandboxPlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    analysis_id: UUID
    sandbox_run_id: UUID
    query_ids: tuple[str, ...]


class SandboxPlanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sandbox_results: dict[str, Any]
    status: str
    limited: bool
    coverage: dict[str, Any]


def _reject_analyze(query_ids: tuple[str, ...]) -> None:
    for query_id in query_ids:
        if _ANALYZE_TOKEN.search(query_id):
            raise ToolInputRejected(f"analyze option is forbidden: {query_id!r}")


def _proposal_from_query_ids(query_ids: tuple[str, ...]) -> MigrationProposal:
    stages = tuple(
        ProposalStage(
            order=index,
            name=query_id,
            description=f"Sandbox validation for candidate query {query_id}.",
            compatibility=("synthetic sandbox fixture only; not production",),
            validation=("capture a plain plan without executing the statement",),
        )
        for index, query_id in enumerate(query_ids, start=1)
    )
    return MigrationProposal(
        stages=stages,
        compatibility_window="synthetic sandbox validation only",
        dual_read_write=(),
        backfill=(),
        cleanup=(),
        risks=(),
        recovery=RecoveryMode.REVERSIBLE,
        rollback_note=_SAFE_ROLLBACK_NOTE,
    )


def _sandbox_spec(plan_resource_limits: ResourceLimits) -> SandboxSpec:
    return SandboxSpec(
        image_digest=_POSTGRES_IMAGE_DIGEST,
        fixture_id=_FIXTURE_ID,
        resource_limits=plan_resource_limits,
        network="none",
        read_only_root=True,
        privileged=False,
    )


def _comparison(plan: object) -> dict[str, Any]:
    env = PlanEnvironment(postgres_version="18.7", settings=frozenset(), fixture_id=_FIXTURE_ID)
    result = compare_plans(env, plan, env, plan)
    return {
        "comparable": result.comparable,
        "differences": list(result.differences),
        "note": result.note,
    }


def _build_results(
    *,
    sandbox_run_id: UUID,
    outcome_status: str,
    outcome_error: str | None,
    plans: Mapping[str, Mapping[str, object]],
    results: tuple[Any, ...],
    execution_limited: bool,
    execution_coverage: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "sandbox_run_id": str(sandbox_run_id),
        "outcome": {
            "status": outcome_status,
            "error_code": outcome_error,
            "plans": {key: dict(value) for key, value in plans.items()},
        },
        "execution": {
            "results": [
                {
                    "query_id": result.query_id,
                    "status": result.status,
                    "error_code": result.error_code,
                    "plan": dict(result.plan) if result.plan is not None else None,
                }
                for result in results
            ],
            "limited": execution_limited,
            "coverage": dict(execution_coverage),
        },
    }


def execute_sandbox_plan(
    backend: ContainerBackend,
    conn_factory: Callable[[], Connection],
    raw: Mapping[str, object],
    context: ToolContext,
    binding: ToolContext,
) -> SandboxPlanOutput:
    try:
        payload = SandboxPlanInput.model_validate(raw)
    except ValidationError as exc:
        raise ToolInputRejected(str(exc)) from exc
    if context.tenant_id != binding.tenant_id or context.analysis_id != binding.analysis_id:
        raise ToolAuthorizationFailure("tenant/analysis context mismatch")
    if payload.analysis_id != binding.analysis_id:
        raise ToolAuthorizationFailure("analysis binding mismatch")
    _reject_analyze(payload.query_ids)

    plan = generate_candidate_plan(
        _proposal_from_query_ids(payload.query_ids),
        fixture_id=_FIXTURE_ID,
        postgres_image_digest=_POSTGRES_IMAGE_DIGEST,
        resource_limits=ResourceLimits(),
    )
    statements = tuple(statement.raw for statement in plan.statements)
    query_ids = tuple(statement.query_id for statement in plan.statements)
    outcome = run_sandbox(backend, _sandbox_spec(plan.resource_limits), statements, query_ids)
    execution = execute_plan(conn_factory, plan)

    if outcome.status == "failed":
        status = "failed"
    elif execution.limited:
        status = "limited"
    else:
        status = "succeeded"
    limited = outcome.status == "failed" or execution.limited

    sandbox_results = _build_results(
        sandbox_run_id=payload.sandbox_run_id,
        outcome_status=outcome.status,
        outcome_error=outcome.error_code,
        plans=outcome.plans,
        results=execution.results,
        execution_limited=execution.limited,
        execution_coverage=execution.coverage,
    )
    coverage: dict[str, Any] = {
        "sandbox_run_id": str(payload.sandbox_run_id),
        "plan_id": plan.plan_id,
        "fixture_id": plan.fixture_id,
        "requested_query_ids": len(payload.query_ids),
        "statements": len(plan.statements),
        "outcome_status": outcome.status,
        "execution_limited": execution.limited,
        "mode": "plain_explain",
        "environment_fingerprint": {
            "postgres_image_digest": _POSTGRES_IMAGE_DIGEST,
            "fixture_id": _FIXTURE_ID,
            "settings": {},
        },
        "comparison": _comparison(plan),
    }
    return SandboxPlanOutput(
        sandbox_results=sandbox_results,
        status=status,
        limited=limited,
        coverage=coverage,
    )


__all__ = [
    "TOOL_DESCRIPTION",
    "TOOL_DESCRIPTION_HASH",
    "TOOL_NAME",
    "TOOL_OUTPUT_CAP_BYTES",
    "TOOL_RETRYABLE",
    "TOOL_SCOPE",
    "TOOL_TIER",
    "TOOL_TIMEOUT_SECONDS",
    "TOOL_VERSION",
    "SandboxPlanInput",
    "SandboxPlanOutput",
    "ToolAuthorizationFailure",
    "ToolContext",
    "ToolInputRejected",
    "execute_sandbox_plan",
]
