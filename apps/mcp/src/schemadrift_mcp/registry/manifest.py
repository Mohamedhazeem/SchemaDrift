from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

_VALID_TIERS = frozenset({1, 2, 3})


class ManifestVerificationError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ToolManifestEntry:
    name: str
    description: str
    input_schema: dict[str, object]
    output_schema: dict[str, object]
    version: str
    tier: int
    scope: str
    description_hash: str
    schema_hash: str


@dataclass(frozen=True, slots=True)
class ToolManifest:
    entries: tuple[ToolManifestEntry, ...]
    manifest_hash: str


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_description_hash(description: str) -> str:
    return _sha256(_canonical_json(description))


def compute_schema_hash(schema: dict[str, object]) -> str:
    return _sha256(_canonical_json(schema))


def _entry_payload(entry: ToolManifestEntry) -> dict[str, object]:
    return {
        "name": entry.name,
        "description": entry.description,
        "input_schema": entry.input_schema,
        "output_schema": entry.output_schema,
        "version": entry.version,
        "tier": entry.tier,
        "scope": entry.scope,
        "description_hash": entry.description_hash,
        "schema_hash": entry.schema_hash,
    }


def compute_manifest_hash(entries: tuple[ToolManifestEntry, ...]) -> str:
    return _sha256(_canonical_json([_entry_payload(entry) for entry in entries]))


def verify_manifest(manifest: ToolManifest) -> None:
    seen: set[str] = set()
    for entry in manifest.entries:
        if not entry.name:
            raise ManifestVerificationError("tool name must not be empty")
        if entry.name in seen:
            raise ManifestVerificationError(f"duplicate tool name: {entry.name!r}")
        seen.add(entry.name)
        if entry.tier not in _VALID_TIERS:
            raise ManifestVerificationError(f"unknown tier for tool {entry.name!r}: {entry.tier}")
        if compute_description_hash(entry.description) != entry.description_hash:
            raise ManifestVerificationError(f"description hash mismatch for tool {entry.name!r}")
        if compute_schema_hash(entry.input_schema) != entry.schema_hash:
            raise ManifestVerificationError(f"schema hash mismatch for tool {entry.name!r}")
    if compute_manifest_hash(manifest.entries) != manifest.manifest_hash:
        raise ManifestVerificationError("manifest hash mismatch")


def _entry_from_dict(data: object) -> ToolManifestEntry:
    if not isinstance(data, dict):
        raise ManifestVerificationError("manifest entry must be a JSON object")
    return ToolManifestEntry(
        name=data["name"],
        description=data["description"],
        input_schema=data["input_schema"],
        output_schema=data["output_schema"],
        version=data["version"],
        tier=data["tier"],
        scope=data["scope"],
        description_hash=data["description_hash"],
        schema_hash=data["schema_hash"],
    )


def load_and_verify(path: Path | str) -> ToolManifest:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        entries = tuple(_entry_from_dict(item) for item in raw["entries"])
        manifest = ToolManifest(entries=entries, manifest_hash=raw["manifest_hash"])
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ManifestVerificationError(f"failed to load manifest: {exc}") from exc
    verify_manifest(manifest)
    return manifest


__all__ = [
    "ManifestVerificationError",
    "ToolManifest",
    "ToolManifestEntry",
    "compute_description_hash",
    "compute_manifest_hash",
    "compute_schema_hash",
    "load_and_verify",
    "verify_manifest",
]
