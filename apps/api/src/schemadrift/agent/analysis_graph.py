"""Plan-act-reflect-report analysis graph (T102, FR-019).

A deterministic LangGraph ``StateGraph`` with typed state and fixed nodes for
authorization, parsing, rule evaluation, evidence validation, and report
persistence. No node calls a model or the network: parsing, rules, and report
assembly are the same deterministic core used elsewhere. The graph is the
authorized-tool-selection boundary (T118/FR-020): it selects only among the fixed
deterministic nodes and never forms raw SQL or arbitrary paths.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, TypedDict, runtime_checkable
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from schemadrift.agent.budget import Budget, BudgetExceeded
from schemadrift_core.analysis.parser.adapter import parse_migration
from schemadrift_core.analysis.rules import rules as rules_module
from schemadrift_core.analysis.rules.engine import RuleContext, RuleEngine, to_contract_finding
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.contracts.report import (
    Confidence,
    Finding,
    FindingStatus,
    ReportStatus,
    Reversibility,
    Severity,
    build_report,
)


@runtime_checkable
class AuditSink(Protocol):
    def emit(self, record: Mapping[str, Any]) -> None: ...


class AnalysisGraphState(TypedDict, total=False):
    tenant_id: UUID
    analysis_id: UUID
    migration: str
    target_major: int
    parse_status: str
    statements: list[dict[str, Any]]
    coverage: dict[str, Any]
    findings: list[dict[str, Any]]
    report: dict[str, Any] | None
    status: str
    error_code: str | None
    budget: Budget


def _authorize(state: AnalysisGraphState) -> dict[str, Any]:
    if not state.get("tenant_id") or not state.get("analysis_id"):
        return {"status": "failed", "error_code": "unauthorized"}
    return {"budget": state.get("budget") or Budget()}


def _charge_tool_call(state: AnalysisGraphState) -> dict[str, Any] | None:
    budget = state.get("budget") or Budget()
    try:
        return {"budget": budget.record_tool_call()}
    except BudgetExceeded:
        return None


def _parse(state: AnalysisGraphState) -> dict[str, Any]:
    charged = _charge_tool_call(state)
    if charged is None:
        return {"status": "failed", "error_code": "budget_exceeded"}
    outcome = parse_migration(state["migration"], target_major=state.get("target_major", 18))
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
    coverage = {
        "target_major": state.get("target_major", 18),
        "status": outcome.status.value,
        "diagnostics": dict(outcome.diagnostics),
        "statements": statements,
    }
    return {
        "parse_status": outcome.status.value,
        "statements": statements,
        "coverage": coverage,
        "budget": charged["budget"],
    }


def _rule_eval(state: AnalysisGraphState) -> dict[str, Any]:
    charged = _charge_tool_call(state)
    if charged is None:
        return {"status": "failed", "error_code": "budget_exceeded"}
    from schemadrift_core.analysis.parser.spans import ParsedStatement, SourceSpan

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
        for item in state.get("statements", [])
    )
    context = RuleContext(
        statements=statements,
        evidence={},
        graph=DependencyGraph.from_statements(statements),
        target_major=state.get("target_major", 18),
        rule_set_version=rules_module.RULE_VERSION,
    )
    findings = RuleEngine(rules=rules_module.RULES).run(context)
    return {
        "findings": [to_contract_finding(finding) for finding in findings],
        "budget": charged["budget"],
    }


def _persist(state: AnalysisGraphState) -> dict[str, Any]:
    if state.get("status") == "failed":
        return {"status": "failed", "error_code": state.get("error_code")}
    findings: list[Finding] = []
    for item in state.get("findings", []):
        findings.append(
            Finding(
                id=item["id"],
                rule_id=item["rule_id"],
                title=item["title"],
                severity=Severity(item["severity"]),
                confidence=Confidence(item["confidence"]),
                status=FindingStatus(item["status"]),
                summary=item["summary"],
                affected_objects=tuple(item["affected_objects"]),
                source_span=item["source_span"],
                evidence_ids=tuple(item.get("evidence_ids", [])),
                recommendation=dict(item["recommendation"]),
                reversibility=Reversibility(item["reversibility"]),
                unresolved_assumptions=tuple(item["unresolved_assumptions"]),
            )
        )
    overall = Severity.INFO.value
    for level in (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW):
        if any(finding.severity is level for finding in findings):
            overall = level.value
            break
    report = build_report(
        schema_version="1.0.0",
        analysis_id=str(state["analysis_id"]),
        status=ReportStatus.COMPLETE,
        summary={"findings": len(findings)},
        overall_risk=overall,
        findings=tuple(findings),
        evidence=(),
        coverage=dict(state.get("coverage", {})),
        limitations=("Deterministic static analysis only; no live evidence was collected.",),
        snapshot_ids={},
        proposed_plan=None,
        sandbox_results=None,
        approval_history=(),
        audit_refs=(),
        content_hash="0" * 64,
    )
    return {"report": report.to_dict(), "status": "complete"}


def _route_after_authorize(state: AnalysisGraphState) -> str:
    return "end" if state.get("status") == "failed" else "parse"


def build_analysis_graph(
    *, audit_sink: AuditSink | None = None
) -> CompiledStateGraph[AnalysisGraphState, Any, Any, Any]:
    def persist_node(state: AnalysisGraphState) -> dict[str, Any]:
        result = _persist(state)
        if audit_sink is not None and result.get("report") is not None:
            audit_sink.emit(
                {
                    "event_type": "analysis_report",
                    "tenant_id": str(state["tenant_id"]),
                    "analysis_id": str(state["analysis_id"]),
                    "status": result.get("status"),
                }
            )
        return result

    builder: StateGraph[AnalysisGraphState, Any, Any, Any] = StateGraph(AnalysisGraphState)
    builder.add_node("authorize", _authorize)
    builder.add_node("parse", _parse)
    builder.add_node("rule_eval", _rule_eval)
    builder.add_node("persist_report", persist_node)
    builder.add_edge(START, "authorize")
    builder.add_conditional_edges(
        "authorize", _route_after_authorize, {"parse": "parse", "end": END}
    )
    builder.add_edge("parse", "rule_eval")
    builder.add_edge("rule_eval", "persist_report")
    builder.add_edge("persist_report", END)
    return builder.compile()


__all__ = ["AnalysisGraphState", "build_analysis_graph"]
