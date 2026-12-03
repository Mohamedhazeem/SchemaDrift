"""No-production-write invariant (T087, CON-1, FR-039, SC-003).

Proves, using repository source as evidence, that SchemaDrift exposes no
production-write or DDL capability: no forbidden production-write tool name, no
``EXPLAIN ANALYZE``, no raw-SQL-string execution endpoint, and no shell
execution primitive. The deterministic scan is reused from
``scripts/ci/check_no_production_write_tools.py`` (the single source of truth)
instead of being reimplemented here. A final sub-check asserts the MCP tool
manifest exposes no write-tier tool, skipping gracefully while the manifest
(T096) does not yet exist. Offline and deterministic; no live database required.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
from functools import lru_cache
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
_CHECK_SCRIPT = REPO_ROOT / "scripts" / "ci" / "check_no_production_write_tools.py"
_MANIFEST_MODULE = "schemadrift_mcp.registry.manifest"
_MANIFEST_ATTRS = ("MANIFEST", "TOOL_MANIFEST", "TOOLS", "REGISTRY", "ENTRIES")
_NAME_KEYS = ("name", "tool", "tool_name", "id")
_TIER_KEYS = ("tier", "autonomy_tier")
_WRITE_TOOL_NAME = re.compile(
    r"(prod_write|production_write|execute_ddl|run_migration|apply_migration|"
    r"write_production|production_ddl|exec_ddl|run_ddl)",
    re.IGNORECASE,
)


def _load_check_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "schemadrift_ci_check_no_production_write_tools", _CHECK_SCRIPT
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=1)
def _scan_findings() -> tuple[str, ...]:
    module = _load_check_module()
    findings = module.check(REPO_ROOT)
    return tuple(findings)


def test_source_scan_reports_no_forbidden_capability() -> None:
    assert _scan_findings() == ()


def test_no_production_write_tool_name_in_source() -> None:
    assert [finding for finding in _scan_findings() if "PWR001" in finding] == []


def test_no_explain_analyze_in_source() -> None:
    assert [finding for finding in _scan_findings() if "PWR002" in finding] == []


def test_no_raw_sql_or_shell_execution_in_source() -> None:
    assert [
        finding for finding in _scan_findings() if finding.startswith(("PWR003", "PWR004"))
    ] == []


def _load_manifest() -> ModuleType | None:
    try:
        return importlib.import_module(_MANIFEST_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name is not None and exc.name.startswith("schemadrift_mcp.registry"):
            return None
        raise


def _entry_name(entry: object) -> str | None:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        for key in _NAME_KEYS:
            value = entry.get(key)
            if isinstance(value, str):
                return value
        return None
    for key in _NAME_KEYS:
        value = getattr(entry, key, None)
        if isinstance(value, str):
            return value
    return None


def _entry_tier(entry: object) -> int:
    if isinstance(entry, dict):
        for key in _TIER_KEYS:
            value = entry.get(key)
            if isinstance(value, int):
                return value
        return 0
    for key in _TIER_KEYS:
        value = getattr(entry, key, None)
        if isinstance(value, int):
            return value
    return 0


def _looks_like_tool_entry(value: object) -> bool:
    if isinstance(value, str):
        return False
    if isinstance(value, dict):
        return any(key in value for key in (*_NAME_KEYS, *_TIER_KEYS))
    return any(hasattr(value, key) for key in (*_NAME_KEYS, *_TIER_KEYS))


def _tools_from(raw: object) -> list[tuple[str, int]]:
    if isinstance(raw, dict):
        tools: list[tuple[str, int]] = []
        for key, value in raw.items():
            name = _entry_name(value) or (key if isinstance(key, str) else None)
            if name is not None:
                tools.append((name, _entry_tier(value)))
        return tools
    if isinstance(raw, (list, tuple, set, frozenset)):
        tools = []
        for value in raw:
            name = _entry_name(value)
            if name is not None:
                tools.append((name, _entry_tier(value)))
        return tools
    return []


def _collect_tools(module: ModuleType) -> list[tuple[str, int]] | None:
    raw: object | None = None
    for attr in _MANIFEST_ATTRS:
        if hasattr(module, attr):
            raw = getattr(module, attr)
            break
    if raw is None:
        for name, value in vars(module).items():
            if name.startswith("_"):
                continue
            if (
                isinstance(value, (list, tuple, set, frozenset))
                and value
                and all(_looks_like_tool_entry(item) for item in value)
            ):
                raw = value
                break
    if raw is None:
        return None
    return _tools_from(raw)


def test_manifest_exposes_no_write_tier_tool() -> None:
    module = _load_manifest()
    if module is None:
        pytest.skip("schemadrift_mcp.registry.manifest not importable yet (T096)")
    tools = _collect_tools(module)
    if tools is None:
        pytest.skip("manifest importable but no tool collection could be located")
    write_tier = [(name, tier) for name, tier in tools if tier >= 2]
    write_named = [name for name, _ in tools if _WRITE_TOOL_NAME.search(name)]
    assert write_tier == []
    assert write_named == []
