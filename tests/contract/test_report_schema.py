from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from schemadrift_core.contracts.report import (
    Confidence,
    Finding,
    FindingStatus,
    ReportStatus,
    Reversibility,
    Severity,
    build_report,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "packages" / "contracts" / "schemas" / "report.schema.json"

_ID_A = "0197f3b2-0000-4000-8000-000000000001"
_ID_B = "0197f3b2-0000-4000-8000-000000000002"
_HASH = "a" * 64


def _load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _validate(instance: Any, schema: dict[str, Any], path: str = "$") -> None:
    raw_type = schema.get("type")
    types = raw_type if isinstance(raw_type, list) else ([raw_type] if raw_type else [])
    if "null" in types and instance is None:
        return
    if "enum" in schema:
        assert instance in schema["enum"], f"{path}: {instance!r} not in enum {schema['enum']}"
    if "object" in types:
        assert isinstance(instance, dict), f"{path}: expected object"
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(instance) - set(properties)
            assert not extra, f"{path}: unexpected additional properties {sorted(extra)}"
        for key in schema.get("required", []):
            assert key in instance, f"{path}: missing required property {key!r}"
        for key, subschema in properties.items():
            if key in instance:
                _validate(instance[key], subschema, f"{path}.{key}")
    if "array" in types:
        assert isinstance(instance, list), f"{path}: expected array"
        items = schema.get("items")
        if isinstance(items, dict):
            for index, value in enumerate(instance):
                _validate(value, items, f"{path}[{index}]")
    if "string" in types:
        assert isinstance(instance, str), f"{path}: expected string"
        if "minLength" in schema:
            assert len(instance) >= schema["minLength"], f"{path}: shorter than minLength"


def _finding(**overrides: Any) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "id": _ID_A,
        "rule_id": "DROP_COLUMN_REFERENCED",
        "title": "Dropped column is referenced",
        "severity": "high",
        "confidence": "high",
        "status": "confirmed",
        "summary": "Column is read by application code.",
        "affected_objects": [{"kind": "column", "name": "users.legacy"}],
        "source_span": {"start": 0, "end": 42},
        "evidence_ids": [_ID_B],
        "recommendation": {"action": "expand_contract"},
        "reversibility": "backup_restore_required",
        "unresolved_assumptions": [],
    }
    finding.update(overrides)
    return finding


def _complete_sample() -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "analysis_id": _ID_A,
        "status": "complete",
        "summary": {"findings": 1, "critical": 0},
        "overall_risk": "high",
        "findings": [_finding()],
        "evidence": [
            {
                "id": _ID_B,
                "analysis_id": _ID_A,
                "evidence_type": "repository_reference",
                "source_ref": {"kind": "repository"},
                "observed_at": "2026-12-02T00:00:00Z",
                "content_hash": _HASH,
                "validity": "valid",
            }
        ],
        "coverage": {"repository": "full"},
        "limitations": ["No telemetry extension available."],
        "snapshot_ids": {"repository_commit": "deadbeef"},
        "proposed_plan": None,
        "sandbox_results": None,
        "approval_history": [],
        "audit_refs": ["audit-1"],
        "content_hash": _HASH,
    }


def test_report_schema_validates_complete_sample() -> None:
    _validate(_complete_sample(), _load_schema())


def test_report_schema_rejects_bad_severity() -> None:
    sample = _complete_sample()
    sample["findings"][0]["severity"] = "catastrophic"
    with pytest.raises(AssertionError):
        _validate(sample, _load_schema())


def test_report_schema_rejects_bad_status() -> None:
    sample = _complete_sample()
    sample["status"] = "done"
    with pytest.raises(AssertionError):
        _validate(sample, _load_schema())


def test_report_schema_rejects_unknown_finding_key() -> None:
    sample = _complete_sample()
    sample["findings"][0]["unexpected"] = True
    with pytest.raises(AssertionError):
        _validate(sample, _load_schema())


def _typed_finding(**overrides: Any) -> Finding:
    base: dict[str, Any] = {
        "id": _ID_A,
        "rule_id": "DROP_COLUMN_REFERENCED",
        "title": "Dropped column is referenced",
        "severity": Severity.HIGH,
        "confidence": Confidence.HIGH,
        "status": FindingStatus.CONFIRMED,
        "summary": "Column is read by application code.",
        "affected_objects": ({"kind": "column", "name": "users.legacy"},),
        "source_span": {"start": 0, "end": 42},
        "evidence_ids": (_ID_B,),
        "recommendation": {"action": "expand_contract"},
        "reversibility": Reversibility.BACKUP_RESTORE_REQUIRED,
        "unresolved_assumptions": (),
    }
    base.update(overrides)
    return Finding(**base)


def _build(**overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "schema_version": "1.0.0",
        "analysis_id": _ID_A,
        "status": ReportStatus.COMPLETE,
        "summary": {"findings": 1},
        "overall_risk": "high",
        "findings": (_typed_finding(),),
        "evidence": (),
        "coverage": {"repository": "full"},
        "limitations": (),
        "snapshot_ids": {"repository_commit": "deadbeef"},
        "proposed_plan": None,
        "sandbox_results": None,
        "approval_history": (),
        "audit_refs": ("audit-1",),
        "content_hash": _HASH,
    }
    kwargs.update(overrides)
    return build_report(**kwargs)


def test_build_report_output_validates_against_schema() -> None:
    report = _build()
    _validate(report.to_dict(), _load_schema())


def test_build_report_rejects_destructive_finding_without_evidence() -> None:
    finding = _typed_finding(evidence_ids=(), status=FindingStatus.CONFIRMED)
    with pytest.raises(ValueError):
        _build(findings=(finding,))


def test_build_report_allows_unknown_destructive_finding_without_evidence() -> None:
    finding = _typed_finding(evidence_ids=(), status=FindingStatus.UNKNOWN)
    report = _build(findings=(finding,))
    assert report.findings[0].status is FindingStatus.UNKNOWN


def test_build_report_includes_sandbox_results() -> None:
    sandbox_results = {
        "status": "complete",
        "indicative": True,
        "environment_differences": [
            {"kind": "version", "target": "18.7", "sandbox": "18.7"},
            {"kind": "settings", "detail": "work_mem differs"},
        ],
        "statements": [{"index": 0, "plan_status": "plain_plan_only"}],
    }
    report = _build(sandbox_results=sandbox_results)
    data = report.to_dict()
    assert data["sandbox_results"] == sandbox_results
    _validate(data, _load_schema())


def test_build_report_sandbox_results_defaults_to_none() -> None:
    report = build_report(
        schema_version="1.0.0",
        analysis_id=_ID_A,
        status=ReportStatus.COMPLETE,
        summary={"findings": 1},
        overall_risk="high",
        findings=(_typed_finding(),),
        evidence=(),
        coverage={"repository": "full"},
        limitations=(),
        snapshot_ids={"repository_commit": "deadbeef"},
        proposed_plan=None,
        approval_history=(),
        audit_refs=("audit-1",),
        content_hash=_HASH,
    )
    assert report.sandbox_results is None
    _validate(report.to_dict(), _load_schema())


def test_build_report_rejects_non_mapping_sandbox_results() -> None:
    with pytest.raises(ValueError):
        _build(sandbox_results=["not", "a", "mapping"])


def test_build_report_rejects_invalid_status_value() -> None:
    with pytest.raises(ValueError):
        _build(status="complete")


def test_report_status_enum_matches_contract() -> None:
    schema = _load_schema()
    allowed = set(schema["properties"]["status"]["enum"])
    assert {status.value for status in ReportStatus} == allowed
