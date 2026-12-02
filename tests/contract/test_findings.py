from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "packages" / "contracts" / "schemas" / "finding.schema.json"

_ID_A = "0197f3b2-0000-4000-8000-000000000001"
_ID_B = "0197f3b2-0000-4000-8000-000000000002"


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
        "rule_version": "1.0.0",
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


def test_finding_schema_validates_complete_sample() -> None:
    _validate(_finding(), _load_schema())


def test_finding_schema_rejects_unknown_key() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(unexpected=True), _load_schema())


def test_finding_schema_requires_evidence_ids() -> None:
    finding = _finding()
    del finding["evidence_ids"]
    with pytest.raises(AssertionError):
        _validate(finding, _load_schema())


def test_finding_schema_enforces_rule_id_min_length() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(rule_id=""), _load_schema())


def test_finding_schema_enforces_title_min_length() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(title=""), _load_schema())


@pytest.mark.parametrize("severity", ["critical", "high", "medium", "low", "info"])
def test_finding_schema_accepts_valid_severity(severity: str) -> None:
    _validate(_finding(severity=severity), _load_schema())


def test_finding_schema_rejects_bad_severity() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(severity="catastrophic"), _load_schema())


@pytest.mark.parametrize("confidence", ["high", "medium", "low", "unknown"])
def test_finding_schema_accepts_valid_confidence(confidence: str) -> None:
    _validate(_finding(confidence=confidence), _load_schema())


def test_finding_schema_rejects_bad_confidence() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(confidence="certain"), _load_schema())


@pytest.mark.parametrize("status", ["confirmed", "likely", "unknown", "not_applicable"])
def test_finding_schema_accepts_valid_status(status: str) -> None:
    _validate(_finding(status=status), _load_schema())


def test_finding_schema_rejects_bad_status() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(status="done"), _load_schema())


@pytest.mark.parametrize(
    "reversibility",
    ["reversible", "forward_fix_only", "backup_restore_required", "unknown"],
)
def test_finding_schema_accepts_valid_reversibility(reversibility: str) -> None:
    _validate(_finding(reversibility=reversibility), _load_schema())


def test_finding_schema_rejects_bad_reversibility() -> None:
    with pytest.raises(AssertionError):
        _validate(_finding(reversibility="maybe"), _load_schema())
