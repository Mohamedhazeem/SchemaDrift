"""Analysis submission, retrieval, cancellation and resume routes.

``POST /analyses`` validates the upload, binds it to an immutable
:class:`AnalysisRun`, runs the deterministic durable pipeline (parse → rules →
persist findings/evidence), and returns the run with its report (FR-003/040/043,
T124/T125/T126). ``GET /analyses/{id}`` rebuilds the report from the persisted
finding/evidence/approval/audit stores — never by regenerating from coverage.
``POST /analyses/{id}/cancel`` and ``/resume`` provide the typed cancellation and
restart-recovery entry points (FR-025/026, T119/T133). Tenant and actor come from
the verified auth context; unknown or cross-tenant ids return the shared
non-enumerating 404.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from schemadrift.agent.approvals import ApprovalStore
from schemadrift.agent.sandbox_flow import (
    SandboxFlowState,
    SandboxRunner,
    approval_view,
    create_sandbox_approval,
    resume_sandbox,
)
from schemadrift.api.deps import (
    AuthContext,
    DefaultParser,
    InMemoryAuditRefStore,
    InMemoryIdempotencyStore,
    ReferenceDirectory,
    get_analysis_repo,
    get_approval_store,
    get_audit_ref_store,
    get_evidence_repo,
    get_finding_repo,
    get_idempotency_store,
    get_notifier,
    get_object_store,
    get_parser,
    get_reference_directory,
    get_sandbox_runner,
    get_uow,
    require_auth,
)
from schemadrift.api.errors import ErrorCode, cross_tenant, error
from schemadrift.application.analysis_pipeline import AnalysisPipeline, finding_from_dict
from schemadrift.application.artifacts import UploadedMigrationLike, persist_migration
from schemadrift.application.upload import UploadValidationError, validate_upload
from schemadrift_core.application.ports.object_store import ObjectStore
from schemadrift_core.application.ports.repositories import (
    AnalysisRunRepository,
    EvidenceRepository,
    FindingRepository,
    TenantContext,
    UnitOfWork,
    tenant_context,
)
from schemadrift_core.contracts.report import (
    Report,
    ReportStatus,
    build_report,
)
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

router = APIRouter(prefix="/analyses", dependencies=[Depends(require_auth)])

_TARGET_MAJOR = 18
_POSTGRES_SERVER_VERSION = "18.7"
_RULE_SET_VERSION = "1.0.0"
_MODEL_CONFIG_VERSION = "1.0.0"
_RUNBOOK_INDEX_VERSION = "1.0.0"
_TERMINAL_STATUSES = frozenset(
    {
        AnalysisStatus.COMPLETE,
        AnalysisStatus.PARTIAL,
        AnalysisStatus.FAILED,
        AnalysisStatus.CANCELLED,
    }
)


def _parse_uuid(value: str, field: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise error(ErrorCode.VALIDATION_ERROR, message=f"{field} must be a UUID") from None


def _error_response(exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.detail)


def _report_status(status: AnalysisStatus) -> ReportStatus:
    if status is AnalysisStatus.COMPLETE:
        return ReportStatus.COMPLETE
    if status is AnalysisStatus.PARTIAL:
        return ReportStatus.PARTIAL
    if status is AnalysisStatus.FAILED:
        return ReportStatus.FAILED
    if status is AnalysisStatus.AWAITING_APPROVAL:
        return ReportStatus.AWAITING_APPROVAL
    return ReportStatus.CANCELLED


def _approval_history(
    approvals: ApprovalStore, tenant_id: UUID, analysis_id: UUID
) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    for approval in approvals.list_by_analysis(tenant_id, analysis_id):
        history.append(
            {
                "approval_id": str(approval.id),
                "action_type": approval.action_type.value,
                "tier": int(approval.tier),
                "decision": approval.decision.value,
                "execution_status": approval.execution_status.value,
                "requested_at": approval.requested_at.isoformat(),
                "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
                "expires_at": approval.expires_at.isoformat(),
                "action_hash": approval.action_hash.hex(),
            }
        )
    return history


def _report_from_stores(
    run: AnalysisRun,
    *,
    findings: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    approvals: ApprovalStore,
    audit_refs: InMemoryAuditRefStore,
) -> Report:
    checked = tuple(finding_from_dict(item) for item in findings)
    overall = "info"
    for level in ("critical", "high", "medium", "low"):
        if any(finding.severity.value == level for finding in checked):
            overall = level
            break
    coverage = dict(run.coverage)
    limitations = ["Static parse and rule evaluation only; no live evidence was collected."]
    if str(coverage.get("status")) not in {"complete"}:
        limitations.append(
            f"Parser status {coverage.get('status')} "
            f"({coverage.get('diagnostics', {}).get('reason', 'unknown')}); "
            "results are incomplete and must not be treated as safe."
        )
    return build_report(
        schema_version="1.0.0",
        analysis_id=str(run.id),
        status=_report_status(run.status),
        summary={"findings": len(checked)},
        overall_risk=overall,
        findings=checked,
        evidence=tuple(dict(item) for item in evidence),
        coverage=coverage,
        limitations=tuple(limitations),
        snapshot_ids={
            "repository_snapshot_id": str(run.repository_snapshot_id)
            if run.repository_snapshot_id
            else None
        },
        proposed_plan=None,
        sandbox_results=None,
        approval_history=tuple(_approval_history(approvals, run.tenant_id, run.id)),
        audit_refs=audit_refs.list(run.tenant_id, run.id),
        content_hash=run.migration_sha256.hex(),
    )


def _response(run: AnalysisRun, report: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "analysis_id": str(run.id),
        "tenant_id": str(run.tenant_id),
        "project_id": str(run.project_id),
        "status": run.status.value,
        "created_at": run.created_at.isoformat(),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "error_code": run.error_code,
        "coverage": dict(run.coverage),
        "report": report,
    }


def _load_report(
    repo: AnalysisRunRepository,
    findings_repo: FindingRepository,
    evidence_repo: EvidenceRepository,
    approvals: ApprovalStore,
    audit_refs: InMemoryAuditRefStore,
    tenant_id: UUID,
    analysis_id: UUID,
) -> dict[str, Any] | None:
    run = repo.get_by_tenant_and_id(tenant_id, analysis_id)
    if run is None or run.status not in _TERMINAL_STATUSES:
        return None
    findings = [dict(item) for item in findings_repo.list_by_analysis(tenant_id, analysis_id)]
    evidence = [dict(item) for item in evidence_repo.list_by_analysis(tenant_id, analysis_id)]
    return _report_from_stores(
        run, findings=findings, evidence=evidence, approvals=approvals, audit_refs=audit_refs
    ).to_dict()


@router.get("", response_model=None)
async def list_analyses(
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    runs = list(repo.list_by_tenant(auth.tenant_id, limit=limit + 1, offset=offset))
    has_more = len(runs) > limit
    items = [
        {
            "analysis_id": str(run.id),
            "project_id": str(run.project_id),
            "status": run.status.value,
            "created_at": run.created_at.isoformat(),
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "error_code": run.error_code,
        }
        for run in runs[:limit]
    ]
    return {"items": items, "has_more": has_more}


@router.post("", response_model=None)
async def create_analysis(
    migration: Annotated[UploadFile, File()],
    project_id: Annotated[str, Form()],
    database_profile_id: Annotated[str, Form()],
    auth: Annotated[AuthContext, Depends(require_auth)],
    store: Annotated[ObjectStore, Depends(get_object_store)],
    uow: Annotated[UnitOfWork, Depends(get_uow)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    parser: Annotated[DefaultParser, Depends(get_parser)],
    references: Annotated[ReferenceDirectory, Depends(get_reference_directory)],
    findings_repo: Annotated[FindingRepository, Depends(get_finding_repo)],
    evidence_repo: Annotated[EvidenceRepository, Depends(get_evidence_repo)],
    approvals: Annotated[ApprovalStore, Depends(get_approval_store)],
    audit_refs: Annotated[InMemoryAuditRefStore, Depends(get_audit_ref_store)],
    idempotency: Annotated[InMemoryIdempotencyStore, Depends(get_idempotency_store)],
    repository_snapshot_id: Annotated[str | None, Form()] = None,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> dict[str, Any] | JSONResponse:
    project = _parse_uuid(project_id, "project_id")
    profile = _parse_uuid(database_profile_id, "database_profile_id")
    snapshot = (
        _parse_uuid(repository_snapshot_id, "repository_snapshot_id")
        if repository_snapshot_id
        else None
    )
    if idempotency_key:
        existing_id = idempotency.get(auth.tenant_id, idempotency_key)
        if existing_id is not None:
            existing = repo.get_by_tenant_and_id(auth.tenant_id, existing_id)
            if existing is not None:
                report = _load_report(
                    repo,
                    findings_repo,
                    evidence_repo,
                    approvals,
                    audit_refs,
                    auth.tenant_id,
                    existing.id,
                )
                return _response(existing, report)
    content = await migration.read()
    filename = migration.filename or ""
    try:
        uploaded = validate_upload(content, filename=filename)
    except UploadValidationError as exc:
        return _error_response(error(ErrorCode.VALIDATION_ERROR, message=exc.message))
    if not references.has_profile(profile) or not references.has_snapshot(snapshot):
        return _error_response(cross_tenant())
    run_id = uuid4()
    run = AnalysisRun(
        tenant_id=auth.tenant_id,
        id=run_id,
        project_id=project,
        database_profile_id=profile,
        repository_snapshot_id=snapshot,
        requested_by=auth.actor_id,
        migration_artifact_ref=f"{run_id}/migration.sql",
        migration_sha256=uploaded.sha256,
        parser_version=parser.version,
        rule_set_version=_RULE_SET_VERSION,
        model_config_version=_MODEL_CONFIG_VERSION,
        postgres_server_version=_POSTGRES_SERVER_VERSION,
        thread_id=f"{auth.tenant_id}:{run_id}",
        status=AnalysisStatus.QUEUED,
        created_at=datetime.now(UTC),
        started_at=None,
        completed_at=None,
        error_code=None,
        coverage={},
        runbook_index_version=_RUNBOOK_INDEX_VERSION,
        database_profile_revision=references.profile_revision(profile),
        source_commit=references.snapshot_commit(snapshot),
    )
    pipeline = AnalysisPipeline(findings=findings_repo, evidence=evidence_repo)
    sql = uploaded.content.decode(uploaded.encoding)
    outcome = await pipeline.parse(sql, target_major=_TARGET_MAJOR)
    coverage = pipeline.coverage(run, outcome)
    status = pipeline.status(outcome)
    now = datetime.now(UTC)
    run = replace(
        run,
        status=status,
        coverage=coverage,
        started_at=now,
        completed_at=now if status in _TERMINAL_STATUSES else None,
    )
    findings, evidence = pipeline.build(run, coverage)
    built_report = pipeline.report(
        run, status=status, coverage=coverage, findings=findings, evidence=evidence
    )
    ctx = TenantContext(tenant_id=auth.tenant_id, actor_id=auth.actor_id)
    with tenant_context(ctx):
        persist_migration(uow, store, ctx, run, cast(UploadedMigrationLike, uploaded))
        repo.add(run)
        pipeline.persist(run, findings, evidence)
        if idempotency_key:
            idempotency.put(auth.tenant_id, idempotency_key, run.id)
        uow.set_tenant_context(ctx)
        await uow.commit()
    return _response(run, built_report.to_dict())
    return _response(run, report.to_dict())


@router.get("/{analysis_id}", response_model=None)
async def get_analysis(
    analysis_id: UUID,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    findings_repo: Annotated[FindingRepository, Depends(get_finding_repo)],
    evidence_repo: Annotated[EvidenceRepository, Depends(get_evidence_repo)],
    approvals: Annotated[ApprovalStore, Depends(get_approval_store)],
    audit_refs: Annotated[InMemoryAuditRefStore, Depends(get_audit_ref_store)],
) -> dict[str, Any] | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        return _error_response(cross_tenant())
    report = _load_report(
        repo, findings_repo, evidence_repo, approvals, audit_refs, auth.tenant_id, analysis_id
    )
    return _response(run, report)


@router.post("/{analysis_id}/cancel", response_model=None)
async def cancel_analysis(
    analysis_id: UUID,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    uow: Annotated[UnitOfWork, Depends(get_uow)],
    audit_refs: Annotated[InMemoryAuditRefStore, Depends(get_audit_ref_store)],
) -> dict[str, Any] | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        return _error_response(cross_tenant())
    if run.status in _TERMINAL_STATUSES:
        return _response(run, None)
    now = datetime.now(UTC)
    updated = replace(run, status=AnalysisStatus.CANCELLED, completed_at=now)
    ctx = TenantContext(tenant_id=auth.tenant_id, actor_id=auth.actor_id)
    with tenant_context(ctx):
        repo.update_by_tenant_and_id(
            auth.tenant_id, analysis_id, status=AnalysisStatus.CANCELLED, completed_at=now
        )
        audit_refs.add(
            auth.tenant_id, analysis_id, str(uuid5(NAMESPACE_URL, f"{analysis_id}:cancel"))
        )
        uow.set_tenant_context(ctx)
        await uow.commit()
    return _response(updated, None)


@router.post("/{analysis_id}/resume", response_model=None)
async def resume_analysis(
    analysis_id: UUID,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    findings_repo: Annotated[FindingRepository, Depends(get_finding_repo)],
    evidence_repo: Annotated[EvidenceRepository, Depends(get_evidence_repo)],
    approvals: Annotated[ApprovalStore, Depends(get_approval_store)],
    audit_refs: Annotated[InMemoryAuditRefStore, Depends(get_audit_ref_store)],
) -> dict[str, Any] | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        return _error_response(cross_tenant())
    report = _load_report(
        repo, findings_repo, evidence_repo, approvals, audit_refs, auth.tenant_id, analysis_id
    )
    if report is not None:
        return _response(run, report)
    return _response(run, None)


class SandboxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_type: str
    fixture_id: str
    postgres_image_digest: str
    resource_limits: dict[str, Any]
    expected_cost_micro_usd: int = 0
    proposal_id: str | None = None


@router.post("/{analysis_id}/sandbox", response_model=None)
async def request_sandbox(
    analysis_id: UUID,
    body: SandboxRequest,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    approvals: Annotated[ApprovalStore, Depends(get_approval_store)],
    notifier: Annotated[Any, Depends(get_notifier)],
    audit_refs: Annotated[InMemoryAuditRefStore, Depends(get_audit_ref_store)],
) -> dict[str, Any] | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        return _error_response(cross_tenant())
    state: SandboxFlowState = {
        "tenant_id": auth.tenant_id,
        "analysis_id": analysis_id,
        "proposal_id": UUID(body.proposal_id) if body.proposal_id else None,
        "requested_by": auth.actor_id,
        "action_type": body.action_type,
        "fixture_id": body.fixture_id,
        "postgres_image_digest": body.postgres_image_digest,
        "resource_limits": body.resource_limits,
        "expected_cost_micro_usd": body.expected_cost_micro_usd,
    }
    approval = await create_sandbox_approval(state, approvals, notifier)
    audit_refs.add(auth.tenant_id, analysis_id, str(approval.id))
    return {"status": AnalysisStatus.AWAITING_APPROVAL.value, "approval": approval_view(approval)}


@router.post("/{analysis_id}/sandbox/resume", response_model=None)
async def resume_sandbox_route(
    analysis_id: UUID,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
    approvals: Annotated[ApprovalStore, Depends(get_approval_store)],
    runner: Annotated[SandboxRunner, Depends(get_sandbox_runner)],
    audit_refs: Annotated[InMemoryAuditRefStore, Depends(get_audit_ref_store)],
    approval_id: Annotated[str | None, Query()] = None,
) -> dict[str, Any] | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        return _error_response(cross_tenant())
    approvals_for_run = approvals.list_by_analysis(auth.tenant_id, analysis_id)
    if not approvals_for_run:
        return _error_response(error(ErrorCode.VALIDATION_ERROR, message="no sandbox approval"))
    approval = approvals_for_run[0]
    if approval_id is not None and str(approval.id) != approval_id:
        return _error_response(cross_tenant())
    state: SandboxFlowState = {
        "tenant_id": auth.tenant_id,
        "analysis_id": analysis_id,
        "approval_id": approval.id,
    }
    result = resume_sandbox(state, approvals, runner)
    audit_refs.add(auth.tenant_id, analysis_id, str(approval.id))
    return result
