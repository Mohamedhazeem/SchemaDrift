from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel

from schemadrift_mcp.registry.manifest import (
    compute_description_hash,
    compute_schema_hash,
    load_and_verify,
)
from schemadrift_mcp.tools import activity, inspector, repository, runbooks, sandbox, statistics

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = (
    REPO_ROOT / "apps" / "mcp" / "src" / "schemadrift_mcp" / "registry" / "manifest.json"
)

_TOOL_CASES: tuple[tuple[ModuleType, type[BaseModel]], ...] = (
    (inspector, inspector.InspectSchemaCatalogInput),
    (statistics, statistics.InspectQueryStatisticsInput),
    (activity, activity.InspectActivitySnapshotInput),
    (repository, repository.SearchRepositorySymbolsInput),
    (runbooks, runbooks.SearchRunbooksInput),
    (sandbox, sandbox.SandboxPlanInput),
)


@pytest.mark.parametrize(
    ("module", "input_model"),
    _TOOL_CASES,
    ids=[module.TOOL_NAME for module, _ in _TOOL_CASES],
)
def test_manifest_entry_matches_tool_pins(module: ModuleType, input_model: type[BaseModel]) -> None:
    manifest = load_and_verify(MANIFEST_PATH)
    by_name = {entry.name: entry for entry in manifest.entries}
    entry = by_name[module.TOOL_NAME]

    assert entry.description == module.TOOL_DESCRIPTION
    assert entry.description_hash == compute_description_hash(module.TOOL_DESCRIPTION)
    assert entry.input_schema == input_model.model_json_schema()
    assert entry.schema_hash == compute_schema_hash(input_model.model_json_schema())
    assert entry.tier == module.TOOL_TIER
    assert entry.version == module.TOOL_VERSION
    assert entry.scope == module.TOOL_SCOPE


def test_manifest_contains_exactly_the_pinned_tools() -> None:
    manifest = load_and_verify(MANIFEST_PATH)
    pinned = {module.TOOL_NAME for module, _ in _TOOL_CASES}
    assert {entry.name for entry in manifest.entries} == pinned


def test_manifest_pin_divergence_is_detected() -> None:
    manifest = load_and_verify(MANIFEST_PATH)
    entry = {item.name: item for item in manifest.entries}[statistics.TOOL_NAME]
    divergent = entry.description + " (tampered)"
    assert divergent != statistics.TOOL_DESCRIPTION
    assert compute_description_hash(divergent) != entry.description_hash
