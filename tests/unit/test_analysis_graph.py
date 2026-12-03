from __future__ import annotations

from typing import Any
from uuid import uuid4

from schemadrift.agent.analysis_graph import build_analysis_graph
from schemadrift.agent.budget import Budget


class _FakeAuditSink:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def emit(self, record: dict[str, Any]) -> None:
        self.records.append(dict(record))


def test_graph_produces_report_with_finding() -> None:
    graph = build_analysis_graph()

    state = graph.invoke(
        {
            "tenant_id": uuid4(),
            "analysis_id": uuid4(),
            "migration": "ALTER TABLE users DROP COLUMN email;",
            "target_major": 18,
        }
    )

    assert state["status"] == "complete"
    assert state["report"]["status"] == "complete"
    assert state["report"]["findings"]
    assert state["coverage"]["status"] == "complete"


def test_graph_reports_unsupported_as_incomplete() -> None:
    graph = build_analysis_graph()

    state = graph.invoke(
        {
            "tenant_id": uuid4(),
            "analysis_id": uuid4(),
            "migration": "SELECT 1;",
            "target_major": 18,
        }
    )

    assert state["parse_status"] == "unsupported"
    assert state["coverage"]["diagnostics"]["reason"]


def test_graph_fails_closed_without_tenant() -> None:
    graph = build_analysis_graph()

    state = graph.invoke({"migration": "SELECT 1;", "target_major": 18})

    assert state["status"] == "failed"
    assert state["error_code"] == "unauthorized"
    assert state.get("report") is None


def test_budget_exceeded_fails_closed() -> None:
    graph = build_analysis_graph()

    state = graph.invoke(
        {
            "tenant_id": uuid4(),
            "analysis_id": uuid4(),
            "migration": "ALTER TABLE users DROP COLUMN email;",
            "target_major": 18,
            "budget": Budget(max_tool_calls=1),
        }
    )

    assert state["status"] == "failed"
    assert state["error_code"] == "budget_exceeded"


def test_audit_sink_receives_report_event() -> None:
    sink = _FakeAuditSink()
    graph = build_analysis_graph(audit_sink=sink)

    graph.invoke(
        {
            "tenant_id": uuid4(),
            "analysis_id": uuid4(),
            "migration": "ALTER TABLE users DROP COLUMN email;",
            "target_major": 18,
        }
    )

    assert sink.records
    assert sink.records[0]["event_type"] == "analysis_report"
    assert sink.records[0]["status"] == "complete"
