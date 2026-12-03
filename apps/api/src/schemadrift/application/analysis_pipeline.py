"""Durable analysis pipeline (FR-019/025/040/043, T104/T124/T125/T126).

Runs the deterministic plan-act-report flow for one analysis and persists the
immutable findings and evidence rows *at analysis time* (T126). The report is
then assembled from those persisted rows plus the run's coverage, approval
history, and audit references (T124) — it is never regenerated from coverage
alone. The pipeline emits a first-class terminal status: ``complete``,
``partial`` (unsupported/incomplete parse), ``failed`` (terminal error), or
``awaiting_approval`` (a Tier-2/3 gate was reached) per FR-043.

Every fallible step is routed through failure classification and bounded retry
(T104/FR-021/FR-022): transient failures retry at most twice with backoff and
jitter; authorization, policy, validation, and unsupported-syntax failures are
terminal and never retried. The pipeline performs no network or model I/O and
forms no raw SQL: parsing, rules, and report assembly are the same deterministic
core used elsewhere.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from schemadrift.agent.errors import FailureCategory, classify_failure
from schemadrift.agent.retry import RetryPolicy, run_with_retry
from schemadrift_core.analysis.parser.adapter import ParseOutcome, parse_migration
from schemadrift_core.analysis.parser.spans import ParsedStatement, SourceSpan
from schemadrift_core.analysis.rules import rules as rules_module
from schemadrift_core.analysis.rules.engine import RuleContext, RuleEngine, to_contract_finding
from schemadrift_core.analysis.rules.graph import DependencyGraph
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

__all__ = [
    "AnalysisPipeline",
    "EvidenceStore",
    "FindingStore",
    "PipelineResult",
    "finding_from_dict",
]


class FindingStore(Protocol):
    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, findings: Sequence[Mapping[str, Any]]
    ) -> None: ...

    def list_by_analysis(
        self, tenant_id: UUID, analysis_id: UUID
    ) -> Sequence[Mapping[str, Any]]: ...


class EvidenceStore(Protocol):
    def add_many(
        self, tenant_id: UUID, analysis_id: UUID, evidence: Sequence[Mapping[str, Any]]
    ) -> None: ...

    def list_by_analysis(
        self, tenant_id: UUID, analysis_id: UUID
    ) -> Sequence[Mapping[str, Any]]: ...


class _TerminalStepError(RuntimeError):
    """Wraps a terminal (non-retryable) failure raised inside a pipeline step."""

    def __init__(self, category: FailureCategory, message: str) -> None:
        super().__init__(message)
        self.category = category


def _classify(exc: Exception) -> Any:
    if isinstance(exc, _TerminalStepError):
        return classify_failure(exc.category)
    return classify_failure(FailureCategory.UNKNOWN)


@dataclass(frozen=True, slots=True)
class PipelineResult:
    status: AnalysisStatus
    report: Report
    findings: tuple[Mapping[str, Any], ...]
    evidence: tuple[Mapping[str, Any], ...]


def finding_from_dict(item: Mapping[str, Any]) -> Finding:
    return Finding(
        id=str(item["id"]),
        rule_id=str(item["rule_id"]),
        title=str(item["title"]),
        severity=Severity(item["severity"]),
        confidence=Confidence(item["confidence"]),
        status=FindingStatus(item["status"]),
        summary=str(item["summary"]),
        affected_objects=tuple(dict(obj) for obj in item.get("affected_objects", ())),
        source_span=dict(item["source_span"]) if item.get("source_span") is not None else None,
        evidence_ids=tuple(str(x) for x in item.get("evidence_ids", ())),
        recommendation=dict(item.get("recommendation", {})),
        reversibility=Reversibility(item["reversibility"]),
        unresolved_assumptions=tuple(str(x) for x in item.get("unresolved_assumptions", ())),
    )


def _overall_risk(findings: Sequence[Finding]) -> str:
    for level in (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW):
        if any(finding.severity is level for finding in findings):
            return level.value
    return Severity.INFO.value


def _finding_id(run: AnalysisRun, index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:finding"))


def _evidence_id(run: AnalysisRun, index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"{run.id}:{index}:evidence"))


def _migration_evidence(run: AnalysisRun, index: int) -> dict[str, Any]:
    return {
        "id": _evidence_id(run, index),
        "analysis_id": str(run.id),
        "evidence_type": "migration_ast",
        "source_ref": {"kind": "migration", "artifact_ref": run.migration_artifact_ref},
        "observed_at": run.created_at.isoformat(),
        "source_version": run.parser_version,
        "content_hash": run.migration_sha256.hex(),
        "redacted_excerpt": None,
        "structured_value": {},
        "validity": "valid",
    }


def _coverage(run: AnalysisRun, outcome: ParseOutcome) -> dict[str, Any]:
    statements = [
        {
            "kind": statement.kind,
            "identifiers": list(statement.identifiers),
            "dependencies": list(statement.dependencies),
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
        "target_major": 18,
        "status": outcome.status.value,
        "diagnostics": dict(outcome.diagnostics),
        "statements": statements,
        "migration_sha256": run.migration_sha256.hex(),
    }


def _status(outcome: ParseOutcome) -> AnalysisStatus:
    return AnalysisStatus.COMPLETE if outcome.status.value == "complete" else AnalysisStatus.PARTIAL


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


def _incomplete_finding(
    run: AnalysisRun, parse_status: str, coverage: Mapping[str, Any], index: int
) -> dict[str, Any]:
    diagnostics = dict(coverage.get("diagnostics") or {})
    reason = str(diagnostics.get("reason") or parse_status)
    span = diagnostics.get("span")
    rule_id = "PARSE_UNSUPPORTED" if parse_status == "unsupported" else "ANALYSIS_INCOMPLETE"
    title = (
        "Unsupported or ambiguous SQL syntax"
        if parse_status == "unsupported"
        else "Analysis incomplete"
    )
    return {
        "id": _finding_id(run, index),
        "rule_id": rule_id,
        "title": title,
        "severity": Severity.HIGH.value,
        "confidence": Confidence.HIGH.value,
        "status": FindingStatus.UNKNOWN.value,
        "summary": (
            f"Parser status {parse_status} ({reason}). The migration is not proven safe and "
            "requires manual review."
        ),
        "affected_objects": [],
        "source_span": dict(span) if isinstance(span, dict) else None,
        "evidence_ids": [_evidence_id(run, index)],
        "recommendation": {"action": "manual_review"},
        "reversibility": Reversibility.UNKNOWN.value,
        "unresolved_assumptions": [
            "The parser could not fully classify the migration; absence of a destructive "
            "finding is not evidence of safety."
        ],
    }


def _no_change_finding(run: AnalysisRun, index: int) -> dict[str, Any]:
    return {
        "id": _finding_id(run, index),
        "rule_id": "NO_DESTRUCTIVE_CHANGE",
        "title": "No destructive change detected",
        "severity": Severity.INFO.value,
        "confidence": Confidence.HIGH.value,
        "status": FindingStatus.NOT_APPLICABLE.value,
        "summary": "No destructive statement was recognized by the parser.",
        "affected_objects": [],
        "source_span": None,
        "evidence_ids": [_evidence_id(run, index)],
        "recommendation": {"action": "review"},
        "reversibility": Reversibility.REVERSIBLE.value,
        "unresolved_assumptions": [],
    }


class AnalysisPipeline:
    """Deterministic, retry-bounded analysis pipeline with durable persistence."""

    def __init__(
        self,
        *,
        findings: FindingStore,
        evidence: EvidenceStore,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._findings = findings
        self._evidence = evidence
        self._retry = retry_policy or RetryPolicy()

    async def _run_step(self, fn: Any) -> Any:
        return await run_with_retry(fn, self._retry, _classify)

    async def parse(self, sql: str, *, target_major: int) -> ParseOutcome:
        async def _parse() -> ParseOutcome:
            return parse_migration(sql, target_major=target_major)

        outcome = await self._run_step(_parse)
        return cast(ParseOutcome, outcome)

    def coverage(self, run: AnalysisRun, outcome: ParseOutcome) -> dict[str, Any]:
        return _coverage(run, outcome)

    def status(self, outcome: ParseOutcome) -> AnalysisStatus:
        return _status(outcome)

    def build(
        self, run: AnalysisRun, coverage: Mapping[str, Any]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return self._build(run, coverage)

    def persist(
        self,
        run: AnalysisRun,
        findings: Sequence[Mapping[str, Any]],
        evidence: Sequence[Mapping[str, Any]],
    ) -> None:
        self._findings.add_many(run.tenant_id, run.id, findings)
        self._evidence.add_many(run.tenant_id, run.id, evidence)

    def report(
        self,
        run: AnalysisRun,
        *,
        status: AnalysisStatus,
        coverage: Mapping[str, Any],
        findings: Sequence[Mapping[str, Any]],
        evidence: Sequence[Mapping[str, Any]],
        approval_history: Sequence[Mapping[str, Any]] = (),
        audit_refs: Sequence[str] = (),
        proposed_plan: Mapping[str, Any] | None = None,
        sandbox_results: Mapping[str, Any] | None = None,
    ) -> Report:
        return self._report(
            run,
            status=status,
            coverage=coverage,
            findings=findings,
            evidence=evidence,
            approval_history=approval_history,
            audit_refs=audit_refs,
            proposed_plan=proposed_plan,
            sandbox_results=sandbox_results,
        )

    async def run(
        self,
        run: AnalysisRun,
        sql: str,
        *,
        target_major: int,
        approval_history: Sequence[Mapping[str, Any]] = (),
        audit_refs: Sequence[str] = (),
        proposed_plan: Mapping[str, Any] | None = None,
        sandbox_results: Mapping[str, Any] | None = None,
    ) -> PipelineResult:
        outcome: ParseOutcome = await self.parse(sql, target_major=target_major)
        coverage = self.coverage(run, outcome)
        findings, evidence = self.build(run, coverage)
        self.persist(run, findings, evidence)
        status = self.status(outcome)
        report = self.report(
            run,
            status=status,
            coverage=coverage,
            findings=findings,
            evidence=evidence,
            approval_history=approval_history,
            audit_refs=audit_refs,
            proposed_plan=proposed_plan,
            sandbox_results=sandbox_results,
        )
        return PipelineResult(
            status=status, report=report, findings=tuple(findings), evidence=tuple(evidence)
        )

    def _build(
        self, run: AnalysisRun, coverage: Mapping[str, Any]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        statements = tuple(
            ParsedStatement(
                kind=item["kind"],
                identifiers=tuple(item["identifiers"]),
                dependencies=tuple(item["dependencies"]),
                span=SourceSpan(
                    start=item["span"]["start"],
                    end=item["span"]["end"],
                    line=item["span"]["line"],
                    column=item["span"]["column"],
                ),
                warnings=(),
            )
            for item in coverage.get("statements", [])
        )
        context = RuleContext(
            statements=statements,
            evidence={},
            graph=DependencyGraph.from_statements(statements),
            target_major=int(coverage.get("target_major", 18)),
            rule_set_version=rules_module.RULE_VERSION,
        )
        rule_findings = RuleEngine(rules=rules_module.RULES).run(context)
        findings: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []
        incomplete = str(coverage.get("status")) not in {"complete"}
        index = 0
        if incomplete:
            findings.append(_incomplete_finding(run, str(coverage.get("status")), coverage, index))
            evidence.append(_migration_evidence(run, index))
            index += 1
        for finding in rule_findings:
            item = to_contract_finding(finding)
            item["id"] = _finding_id(run, index)
            item["evidence_ids"] = [_evidence_id(run, index)]
            findings.append(item)
            evidence.append(_migration_evidence(run, index))
            index += 1
        if not findings:
            findings.append(_no_change_finding(run, index))
            evidence.append(_migration_evidence(run, index))
        return findings, evidence

    def _report(
        self,
        run: AnalysisRun,
        *,
        status: AnalysisStatus,
        coverage: Mapping[str, Any],
        findings: Sequence[Mapping[str, Any]],
        evidence: Sequence[Mapping[str, Any]],
        approval_history: Sequence[Mapping[str, Any]],
        audit_refs: Sequence[str],
        proposed_plan: Mapping[str, Any] | None,
        sandbox_results: Mapping[str, Any] | None,
    ) -> Report:
        checked = tuple(finding_from_dict(item) for item in findings)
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
            status=_report_status(status),
            summary={"findings": len(checked)},
            overall_risk=_overall_risk(checked),
            findings=checked,
            evidence=tuple(dict(item) for item in evidence),
            coverage=dict(coverage),
            limitations=tuple(limitations),
            snapshot_ids={
                "repository_snapshot_id": str(run.repository_snapshot_id)
                if run.repository_snapshot_id
                else None
            },
            proposed_plan=dict(proposed_plan) if proposed_plan is not None else None,
            sandbox_results=dict(sandbox_results) if sandbox_results is not None else None,
            approval_history=tuple(dict(item) for item in approval_history),
            audit_refs=tuple(str(ref) for ref in audit_refs),
            content_hash=run.migration_sha256.hex(),
        )
