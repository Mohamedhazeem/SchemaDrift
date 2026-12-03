"""Analysis submission and retrieval routes (FR-003, FR-040, FR-043, T032).

``POST /analyses`` binds a validated migration upload to an immutable
:class:`AnalysisRun` owned by the verified tenant; ``GET /analyses/{id}`` returns
the run status and, once complete or partial, a deterministic evidence-backed
report. Tenant and actor are derived from the verified authentication context,
never from the client. Unknown or cross-tenant identifiers return the shared
non-enumerating 404 so resource existence is not disclosed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse

from schemadrift.api.deps import (
    AuthContext,
    DefaultParser,
    ReferenceDirectory,
    get_analysis_repo,
    get_object_store,
    get_parser,
    get_reference_directory,
    get_uow,
    require_auth,
)
from schemadrift.api.errors import ErrorCode, cross_tenant, error
from schemadrift.application.artifacts import UploadedMigrationLike, persist_migration
from schemadrift.application.upload import UploadValidationError, validate_upload
from schemadrift_core.application.ports.object_store import ObjectStore
from schemadrift_core.application.ports.repositories import (
    AnalysisRunRepository,
    TenantContext,
    UnitOfWork,
    tenant_context,
)
from schemadrift_core.contracts.report import (
    Confidence,
    Finding,
    FindingStatus,
    Report,
    ReportStatus,
    Reversibility,
    Severity,
    build_report,
)
from schemadrift_core.domain.analysis import AnalysisRun, AnalysisStatus

router = APIRouter(prefix="/analyses", dependencies=[Depends(require_auth)])

_TARGET_MAJOR = 18
_POSTGRES_SERVER_VERSION = "18.7"
_RULE_SET_VERSION = "1.0.0"
_MODEL_CONFIG_VERSION = "1.0.0"
_RUNBOOK_INDEX_VERSION = "1.0.0"
_TERMINAL_REPORT_STATUSES = frozenset({AnalysisStatus.COMPLETE, AnalysisStatus.PARTIAL})
_COLUMN_KINDS = frozenset(
    {"DROP COLUMN", "ADD COLUMN", "ALTER COLUMN TYPE", "SET NOT NULL", "DROP NOT NULL"}
)
_RULES: dict[str, tuple[str, Severity, Reversibility, str]] = {
    "DROP TABLE": (
        "DESTRUCTIVE_DROP_TABLE",
        Severity.CRITICAL,
        Reversibility.BACKUP_RESTORE_REQUIRED,
        "expand_contract",
    ),
    "DROP COLUMN": (
        "DESTRUCTIVE_DROP_COLUMN",
        Severity.HIGH,
        Reversibility.BACKUP_RESTORE_REQUIRED,
        "expand_contract",
    ),
    "ALTER COLUMN TYPE": (
        "ALTER_COLUMN_TYPE",
        Severity.HIGH,
        Reversibility.FORWARD_FIX_ONLY,
        "expand_contract",
    ),
    "SET NOT NULL": ("SET_NOT_NULL", Severity.MEDIUM, Reversibility.FORWARD_FIX_ONLY, "review"),
    "DROP NOT NULL": ("DROP_NOT_NULL", Severity.LOW, Reversibility.REVERSIBLE, "review"),
    "RENAME": ("RENAME_OBJECT", Severity.MEDIUM, Reversibility.FORWARD_FIX_ONLY, "expand_contract"),
}
_SEVERITY_ORDER = (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW, Severity.INFO)


def _parse_uuid(value: str, field: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise error(ErrorCode.VALIDATION_ERROR, message=f"{field} must be a UUID") from None


def _error_response(exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.detail)


def _coverage(outcome: Any, sha256_hex: str) -> dict[str, Any]:
    statements = [
        {
            "kind": statement.kind,
            "identifiers": list(statement.identifiers),
            "span": {
                "start": statement.span.start,
                "end": statement.span.end,
                "line": statement.span.line,
                "column": statement.span.column,
            },
        }
        for statement in outcome.statements
    ]
    return {
        "target_major": _TARGET_MAJOR,
        "status": outcome.status.value,
        "diagnostics": dict(outcome.diagnostics),
        "statements": statements,
        "migration_sha256": sha256_hex,
    }


def _evidence(run: AnalysisRun, index: int) -> dict[str, Any]:
    return {
        "id": str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:evidence")),
        "analysis_id": str(run.id),
        "evidence_type": "migration",
        "source_ref": {"kind": "migration", "artifact_ref": run.migration_artifact_ref},
        "observed_at": run.created_at.isoformat(),
        "content_hash": run.migration_sha256.hex(),
        "validity": "valid",
    }


def _finding(run: AnalysisRun, statement: dict[str, Any], index: int) -> Finding:
    kind = str(statement["kind"])
    rule_id, severity, reversibility, action = _RULES[kind]
    identifier = statement["identifiers"][0] if statement["identifiers"] else "<unknown>"
    obj_kind = "column" if kind in _COLUMN_KINDS else "table"
    return Finding(
        id=str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:finding")),
        rule_id=rule_id,
        title=f"{kind} on {identifier}",
        severity=severity,
        confidence=Confidence.HIGH,
        status=FindingStatus.CONFIRMED,
        summary=f"Parsed statement {kind} targets {identifier}.",
        affected_objects=({"kind": obj_kind, "name": identifier},),
        source_span=dict(statement["span"]),
        evidence_ids=(str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:evidence")),),
        recommendation={"action": action},
        reversibility=reversibility,
        unresolved_assumptions=("No target schema or repository snapshot evidence was inspected.",),
    )


def _overall_risk(findings: tuple[Finding, ...]) -> str:
    for severity in _SEVERITY_ORDER:
        if any(finding.severity is severity for finding in findings):
            return severity.value
    return Severity.INFO.value


def _incomplete_finding(
    run: AnalysisRun, parse_status: str, diagnostics: dict[str, Any], index: int
) -> Finding:
    reason = str(diagnostics.get("reason") or parse_status)
    span = diagnostics.get("span")
    rule_id = "PARSE_UNSUPPORTED" if parse_status == "unsupported" else "ANALYSIS_INCOMPLETE"
    title = (
        "Unsupported or ambiguous SQL syntax"
        if parse_status == "unsupported"
        else "Analysis incomplete"
    )
    return Finding(
        id=str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:finding")),
        rule_id=rule_id,
        title=title,
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        status=FindingStatus.UNKNOWN,
        summary=(
            f"Parser status {parse_status} ({reason}); the migration is not proven safe and "
            "requires manual review."
        ),
        affected_objects=(),
        source_span=dict(span) if isinstance(span, dict) else None,
        evidence_ids=(str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:evidence")),),
        recommendation={"action": "manual_review"},
        reversibility=Reversibility.UNKNOWN,
        unresolved_assumptions=(
            "The parser could not fully classify the migration; absence of a destructive "
            "finding is not evidence of safety.",
        ),
    )


def _report_for(run: AnalysisRun) -> Report:
    parse_status = str(run.coverage.get("status") or "complete")
    diagnostics = dict(run.coverage.get("diagnostics") or {})
    statements = [item for item in (run.coverage.get("statements") or []) if item["kind"] in _RULES]
    findings: list[Finding] = []
    evidence: list[dict[str, Any]] = []
    incomplete = parse_status not in {"complete"}
    if incomplete:
        index = 0
        findings.append(_incomplete_finding(run, parse_status, diagnostics, index))
        evidence.append(_evidence(run, index))
    for statement in statements:
        index = len(findings)
        findings.append(_finding(run, statement, index))
        evidence.append(_evidence(run, index))
    if not findings:
        index = len(statements)
        findings.append(
            Finding(
                id=str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:finding")),
                rule_id="NO_DESTRUCTIVE_CHANGE",
                title="No destructive change detected",
                severity=Severity.INFO,
                confidence=Confidence.HIGH,
                status=FindingStatus.NOT_APPLICABLE,
                summary="No destructive statement was recognized by the parser.",
                affected_objects=(),
                source_span=None,
                evidence_ids=(str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:evidence")),),
                recommendation={"action": "review"},
                reversibility=Reversibility.REVERSIBLE,
                unresolved_assumptions=(),
            )
        )
        evidence.append(_evidence(run, index))
    status = (
        ReportStatus.COMPLETE
        if not incomplete and run.status is AnalysisStatus.COMPLETE
        else ReportStatus.PARTIAL
    )
    limitations = (
        "Static parse only; no live database, telemetry, or repository evidence was collected."
    )
    if incomplete:
        limitations += (
            f" Parser status {parse_status} ({diagnostics.get('reason', 'unknown')}); "
            "results are incomplete and must not be treated as safe."
        )
    return build_report(
        schema_version="1.0.0",
        analysis_id=str(run.id),
        status=status,
        summary={"findings": len(findings)},
        overall_risk=_overall_risk(tuple(findings)),
        findings=tuple(findings),
        evidence=tuple(evidence),
        coverage=dict(run.coverage),
        limitations=(limitations,),
        snapshot_ids={
            "repository_snapshot_id": str(run.repository_snapshot_id)
            if run.repository_snapshot_id
            else None
        },
        proposed_plan=None,
        sandbox_results=None,
        approval_history=(),
        audit_refs=(),
        content_hash=run.migration_sha256.hex(),
    )


def _response(run: AnalysisRun, report: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "analysis_id": str(run.id),
        "tenant_id": str(run.tenant_id),
        "project_id": str(run.project_id),
        "status": run.status.value,
        "created_at": run.created_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "error_code": run.error_code,
        "coverage": dict(run.coverage),
        "report": report,
    }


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
    repository_snapshot_id: Annotated[str | None, Form()] = None,
) -> dict[str, Any] | JSONResponse:
    project = _parse_uuid(project_id, "project_id")
    profile = _parse_uuid(database_profile_id, "database_profile_id")
    snapshot = (
        _parse_uuid(repository_snapshot_id, "repository_snapshot_id")
        if repository_snapshot_id
        else None
    )
    content = await migration.read()
    filename = migration.filename or ""
    try:
        uploaded = validate_upload(content, filename=filename)
    except UploadValidationError as exc:
        return _error_response(error(ErrorCode.VALIDATION_ERROR, message=exc.message))
    if not references.has_profile(profile) or not references.has_snapshot(snapshot):
        return _error_response(cross_tenant())
    outcome = parser.parse(uploaded.content.decode(uploaded.encoding), target_major=_TARGET_MAJOR)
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
        coverage=_coverage(outcome, uploaded.sha256.hex()),
        runbook_index_version=_RUNBOOK_INDEX_VERSION,
        database_profile_revision=references.profile_revision(profile),
        source_commit=references.snapshot_commit(snapshot),
    )
    ctx = TenantContext(tenant_id=auth.tenant_id, actor_id=auth.actor_id)
    with tenant_context(ctx):
        persist_migration(uow, store, ctx, run, cast(UploadedMigrationLike, uploaded))
        repo.add(run)
        uow.set_tenant_context(ctx)
        await uow.commit()
    return _response(run, None)


@router.get("/{analysis_id}", response_model=None)
async def get_analysis(
    analysis_id: UUID,
    auth: Annotated[AuthContext, Depends(require_auth)],
    repo: Annotated[AnalysisRunRepository, Depends(get_analysis_repo)],
) -> dict[str, Any] | JSONResponse:
    run = repo.get_by_tenant_and_id(auth.tenant_id, analysis_id)
    if run is None:
        return _error_response(cross_tenant())
    report = _report_for(run).to_dict() if run.status in _TERMINAL_REPORT_STATUSES else None
    return _response(run, report)
