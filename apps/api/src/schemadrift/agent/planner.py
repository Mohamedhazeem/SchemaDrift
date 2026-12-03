"""Authorized-tool planner (T118, FR-020).

Deterministic selection of the next tool from a fixed allowlist. The planner can
only choose among tools the caller is currently authorized for; it never forms raw
SQL, shell, or arbitrary network/filesystem paths. An unknown or unauthorized tool
name fails closed. This is the planner half of the plan-act boundary; the analysis
graph (T102) is the executor.
"""

from __future__ import annotations

from dataclasses import dataclass


class UnauthorizedTool(RuntimeError):
    """Raised when a requested tool is not in the authorized allowlist."""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    tier: int
    scope: str


_ALLOWLIST: dict[str, ToolSpec] = {
    "inspect_schema": ToolSpec("inspect_schema", 1, "schema:read"),
    "inspect_statistics": ToolSpec("inspect_statistics", 1, "statistics:read"),
    "inspect_activity": ToolSpec("inspect_activity", 1, "activity:read"),
    "search_repository": ToolSpec("search_repository", 1, "repository:read"),
    "search_runbooks": ToolSpec("search_runbooks", 1, "runbooks:read"),
    "sandbox_plan": ToolSpec("sandbox_plan", 2, "sandbox:apply"),
    "explain_candidate_plan": ToolSpec("explain_candidate_plan", 2, "sandbox:apply"),
    "save_proposal": ToolSpec("save_proposal", 2, "proposal:write"),
}


def authorized_tool_names() -> frozenset[str]:
    return frozenset(_ALLOWLIST)


def select_tool(name: str, *, authorized: frozenset[str]) -> ToolSpec:
    """Return the tool spec if ``name`` is authorized, else fail closed."""
    if name not in authorized:
        raise UnauthorizedTool(f"tool not authorized: {name!r}")
    spec = _ALLOWLIST.get(name)
    if spec is None:
        raise UnauthorizedTool(f"unknown tool: {name!r}")
    return spec


__all__ = ["ToolSpec", "UnauthorizedTool", "authorized_tool_names", "select_tool"]
