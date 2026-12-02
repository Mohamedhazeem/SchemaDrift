from __future__ import annotations

import json
from dataclasses import asdict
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


def _entry(
    name: str = "estimate_row_count",
    description: str = "Estimate the row count from the catalog.",
    input_schema: dict[str, object] | None = None,
    output_schema: dict[str, object] | None = None,
    version: str = "1.0.0",
    tier: int = 1,
    scope: str = "catalog:read",
    description_hash: str | None = None,
    schema_hash: str | None = None,
) -> ToolManifestEntry:
    schema = input_schema if input_schema is not None else {"type": "object"}
    out = output_schema if output_schema is not None else {"type": "object"}
    return ToolManifestEntry(
        name=name,
        description=description,
        input_schema=schema,
        output_schema=out,
        version=version,
        tier=tier,
        scope=scope,
        description_hash=description_hash or compute_description_hash(description),
        schema_hash=schema_hash or compute_schema_hash(schema),
    )


def _manifest(entries: list[ToolManifestEntry]) -> ToolManifest:
    frozen = tuple(entries)
    return ToolManifest(entries=frozen, manifest_hash=compute_manifest_hash(frozen))


def _write_manifest(path: Path, manifest: ToolManifest) -> None:
    payload = {
        "entries": [asdict(entry) for entry in manifest.entries],
        "manifest_hash": manifest.manifest_hash,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_valid_manifest_verifies() -> None:
    manifest = _manifest([_entry()])
    assert verify_manifest(manifest) is None


def test_tampered_description_fails() -> None:
    entry = _entry()
    tampered = ToolManifestEntry(
        name=entry.name,
        description="tampered description",
        input_schema=entry.input_schema,
        output_schema=entry.output_schema,
        version=entry.version,
        tier=entry.tier,
        scope=entry.scope,
        description_hash=entry.description_hash,
        schema_hash=entry.schema_hash,
    )
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest([tampered]))


def test_tampered_schema_fails() -> None:
    entry = _entry()
    tampered = ToolManifestEntry(
        name=entry.name,
        description=entry.description,
        input_schema={"type": "string"},
        output_schema=entry.output_schema,
        version=entry.version,
        tier=entry.tier,
        scope=entry.scope,
        description_hash=entry.description_hash,
        schema_hash=entry.schema_hash,
    )
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest([tampered]))


def test_duplicate_names_fail() -> None:
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest([_entry(name="dup"), _entry(name="dup")]))


@pytest.mark.parametrize("bad_tier", [0, 4, -1, 99])
def test_tier_out_of_range_fails(bad_tier: int) -> None:
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest([_entry(tier=bad_tier)]))


def test_empty_name_fails() -> None:
    with pytest.raises(ManifestVerificationError):
        verify_manifest(_manifest([_entry(name="")]))


def test_hashes_are_deterministic() -> None:
    assert compute_description_hash("stable") == compute_description_hash("stable")
    assert compute_schema_hash({"type": "object"}) == compute_schema_hash({"type": "object"})
    assert compute_schema_hash({"a": 1, "b": 2}) == compute_schema_hash({"b": 2, "a": 1})


def test_manifest_hash_changes_when_entry_changes() -> None:
    base = _manifest([_entry()])
    changed = _manifest([_entry(description="a different description")])
    assert base.manifest_hash != changed.manifest_hash


def test_load_and_verify_roundtrip(tmp_path: Path) -> None:
    manifest = _manifest([_entry()])
    path = tmp_path / "manifest.json"
    _write_manifest(path, manifest)
    loaded = load_and_verify(path)
    assert loaded.manifest_hash == manifest.manifest_hash
    assert loaded.entries[0].name == "estimate_row_count"


def test_load_and_verify_fails_closed_on_tamper(tmp_path: Path) -> None:
    manifest = _manifest([_entry()])
    path = tmp_path / "manifest.json"
    _write_manifest(path, manifest)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["entries"][0]["description"] = "tampered"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ManifestVerificationError):
        load_and_verify(path)


def test_load_and_verify_fails_closed_on_missing_keys(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text(json.dumps({"entries": [{"name": "x"}]}), encoding="utf-8")
    with pytest.raises(ManifestVerificationError):
        load_and_verify(path)


def test_load_and_verify_fails_closed_on_malformed_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ManifestVerificationError):
        load_and_verify(path)
