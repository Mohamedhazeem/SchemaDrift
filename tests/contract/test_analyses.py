from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = REPO_ROOT / "packages" / "contracts" / "schemas"

_ID_A = "0197f3b2-0000-4000-8000-000000000001"
_ID_B = "0197f3b2-0000-4000-8000-000000000002"
_ID_C = "0197f3b2-0000-4000-8000-000000000003"
_HASH = "a" * 64

_STATUSES = (
    "queued",
    "running",
    "partial",
    "complete",
    "awaiting_approval",
    "failed",
    "cancelled",
)


def _load(name: str) -> dict[str, Any]:
    return json.loads((SCHEMAS_DIR / name).read_text(encoding="utf-8"))


def _type_list(schema: dict[str, Any]) -> list[str]:
    raw = schema.get("type")
    if isinstance(raw, list):
        return [entry for entry in raw if isinstance(entry, str)]
    return [raw] if isinstance(raw, str) else []


def _validate(instance: Any, schema: dict[str, Any], path: str = "$") -> None:
    types = _type_list(schema)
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
        if "maxLength" in schema:
            assert len(instance) <= schema["maxLength"], f"{path}: longer than maxLength"
        if "pattern" in schema:
            import re

            assert re.match(schema["pattern"], instance), f"{path}: {instance!r} !~ pattern"
    if "integer" in types:
        assert isinstance(instance, int) and not isinstance(instance, bool), (
            f"{path}: expected integer"
        )
        if "minimum" in schema:
            assert instance >= schema["minimum"], f"{path}: below minimum"
        if "maximum" in schema:
            assert instance <= schema["maximum"], f"{path}: above maximum"


def _request(**overrides: Any) -> dict[str, Any]:
    request: dict[str, Any] = {
        "project_id": _ID_A,
        "database_profile_id": _ID_B,
        "repository_snapshot_id": _ID_C,
        "migration_sha256": _HASH,
        "migration_filename": "migration.sql",
        "migration_size_bytes": 128,
    }
    request.update(overrides)
    return request


def _response(**overrides: Any) -> dict[str, Any]:
    response: dict[str, Any] = {
        "analysis_id": _ID_A,
        "tenant_id": _ID_B,
        "project_id": _ID_C,
        "status": "queued",
        "created_at": "2026-12-02T12:00:00Z",
        "completed_at": None,
        "error_code": None,
        "coverage": {},
        "report": None,
    }
    response.update(overrides)
    return response


def test_valid_request_validates() -> None:
    _validate(_request(), _load("analysis-request.schema.json"))


def test_request_rejects_unknown_field() -> None:
    with pytest.raises(AssertionError):
        _validate(_request(unexpected=True), _load("analysis-request.schema.json"))


def test_request_rejects_oversize_migration() -> None:
    with pytest.raises(AssertionError):
        _validate(_request(migration_size_bytes=1_048_577), _load("analysis-request.schema.json"))


def test_request_rejects_empty_migration() -> None:
    with pytest.raises(AssertionError):
        _validate(_request(migration_size_bytes=0), _load("analysis-request.schema.json"))


def test_request_rejects_uppercase_sha256() -> None:
    with pytest.raises(AssertionError):
        _validate(_request(migration_sha256="A" * 64), _load("analysis-request.schema.json"))


def test_request_rejects_short_sha256() -> None:
    with pytest.raises(AssertionError):
        _validate(_request(migration_sha256="abc"), _load("analysis-request.schema.json"))


def test_request_allows_null_snapshot() -> None:
    _validate(_request(repository_snapshot_id=None), _load("analysis-request.schema.json"))


def test_valid_response_validates() -> None:
    _validate(_response(), _load("analysis-response.schema.json"))


@pytest.mark.parametrize("status", _STATUSES)
def test_response_accepts_every_status(status: str) -> None:
    _validate(_response(status=status), _load("analysis-response.schema.json"))


def test_response_rejects_unknown_status() -> None:
    with pytest.raises(AssertionError):
        _validate(_response(status="done"), _load("analysis-response.schema.json"))


def test_response_rejects_additional_property() -> None:
    with pytest.raises(AssertionError):
        _validate(_response(extra=True), _load("analysis-response.schema.json"))


def test_response_requires_analysis_id() -> None:
    sample = _response()
    del sample["analysis_id"]
    with pytest.raises(AssertionError):
        _validate(sample, _load("analysis-response.schema.json"))


def test_response_allows_report_object() -> None:
    _validate(_response(report={"status": "complete"}), _load("analysis-response.schema.json"))
