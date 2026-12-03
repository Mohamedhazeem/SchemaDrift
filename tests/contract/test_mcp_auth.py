from __future__ import annotations

import json
from pathlib import Path

import pytest

from schemadrift_mcp.registry.manifest import (
    ManifestVerificationError,
    ToolManifest,
    ToolManifestEntry,
    compute_description_hash,
    compute_manifest_hash,
    compute_schema_hash,
    load_and_verify,
    verify_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = (
    REPO_ROOT / "apps" / "mcp" / "src" / "schemadrift_mcp" / "registry" / "manifest.json"
)

_FORBIDDEN_SCOPE_TOKENS = (
    "write",
    "ddl",
    "drop",
    "delete",
    "update",
    "insert",
    "alter",
    "truncate",
    "modify",
    "grant",
)


def test_shipped_manifest_verifies() -> None:
    manifest = load_and_verify(MANIFEST_PATH)
    assert manifest.entries


def test_manifest_scopes_are_read_only_or_sandbox_scoped() -> None:
    for entry in load_and_verify(MANIFEST_PATH).entries:
        lowered = entry.scope.lower()
        for token in _FORBIDDEN_SCOPE_TOKENS:
            assert token not in lowered, f"{entry.name} scope {entry.scope!r} looks writable"


def test_manifest_input_schemas_forbid_extra_properties() -> None:
    for entry in load_and_verify(MANIFEST_PATH).entries:
        assert entry.input_schema.get("additionalProperties") is False, entry.name


def _entry(**overrides: object) -> ToolManifestEntry:
    description = "Pinned tool description for contract testing purposes only."
    input_schema = {"type": "object", "properties": {}, "additionalProperties": False}
    base: dict[str, object] = {
        "name": "contract_probe_tool",
        "description": description,
        "input_schema": input_schema,
        "output_schema": {"type": "object"},
        "version": "1.0.0",
        "tier": 1,
        "scope": "catalog:read",
        "description_hash": compute_description_hash(description),
        "schema_hash": compute_schema_hash(input_schema),
    }
    base.update(overrides)
    return ToolManifestEntry(**base)  # type: ignore[arg-type]


def _manifest(*entries: ToolManifestEntry) -> ToolManifest:
    return ToolManifest(entries=entries, manifest_hash=compute_manifest_hash(entries))


def test_unknown_tier_is_rejected() -> None:
    entry = _entry(tier=9)
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest(entry))


def test_empty_name_is_rejected() -> None:
    entry = _entry(name="")
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest(entry))


def test_duplicate_tool_names_are_rejected() -> None:
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest(_entry(), _entry()))


def test_description_hash_mismatch_is_rejected() -> None:
    entry = _entry(description_hash="0" * 64)
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest(entry))


def test_schema_hash_mismatch_is_rejected() -> None:
    entry = _entry(schema_hash="0" * 64)
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest(entry))


def test_manifest_hash_mismatch_is_rejected() -> None:
    manifest = _manifest(_entry())
    tampered = ToolManifest(entries=manifest.entries, manifest_hash="0" * 64)
    with pytest.raises(ManifestVerificationError):
        verify_manifest(tampered)


def test_malformed_manifest_file_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "manifest.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ManifestVerificationError):
        load_and_verify(bad)


def test_manifest_with_missing_entries_key_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "manifest.json"
    bad.write_text(json.dumps({"manifest_hash": "0" * 64}), encoding="utf-8")
    with pytest.raises(ManifestVerificationError):
        load_and_verify(bad)
