from __future__ import annotations

import pytest

from schemadrift.agent.planner import (
    UnauthorizedTool,
    authorized_tool_names,
    select_tool,
)


def test_select_authorized_tool_returns_spec() -> None:
    spec = select_tool("inspect_schema", authorized=frozenset({"inspect_schema"}))

    assert spec.name == "inspect_schema"
    assert spec.tier == 1
    assert spec.scope == "schema:read"


def test_unauthorized_tool_fails_closed() -> None:
    with pytest.raises(UnauthorizedTool):
        select_tool("sandbox_plan", authorized=frozenset({"inspect_schema"}))


def test_unknown_tool_fails_closed() -> None:
    with pytest.raises(UnauthorizedTool):
        select_tool("run_shell", authorized=frozenset({"run_shell"}))


def test_allowlist_is_fixed_and_has_no_raw_sql_tool() -> None:
    names = authorized_tool_names()

    assert "inspect_schema" in names
    assert all("sql" not in name and "shell" not in name and "exec" not in name for name in names)


def test_tier_two_tools_are_distinct() -> None:
    spec = select_tool("sandbox_plan", authorized=frozenset({"sandbox_plan"}))

    assert spec.tier == 2
    assert spec.scope == "sandbox:apply"
