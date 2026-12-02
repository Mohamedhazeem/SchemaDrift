from __future__ import annotations

import pytest

from schemadrift_core.analysis.parser.spans import ParsedStatement, SourceSpan
from schemadrift_core.analysis.rules.graph import (
    MAX_EDGES,
    MAX_NODES,
    DependencyGraph,
    GraphLimitError,
)


def test_limits_are_the_documented_constants() -> None:
    assert MAX_NODES == 10_000
    assert MAX_EDGES == 50_000


def test_graph_limit_error_is_value_error() -> None:
    assert issubclass(GraphLimitError, ValueError)


def test_add_nodes_edges_and_neighbors() -> None:
    graph = DependencyGraph()
    graph.add_node("a")
    graph.add_node("b")
    graph.add_edge("a", "b")
    graph.add_edge("a", "c")
    assert graph.neighbors("a") == frozenset({"b", "c"})
    assert graph.neighbors("b") == frozenset()
    assert graph.neighbors("missing") == frozenset()


def test_add_edge_is_idempotent_for_duplicate_pairs() -> None:
    graph = DependencyGraph()
    graph.add_edge("a", "b")
    graph.add_edge("a", "b")
    assert graph.neighbors("a") == frozenset({"b"})


def test_reachable_respects_depth_bound() -> None:
    graph = DependencyGraph()
    for index in range(5):
        graph.add_edge(f"n{index}", f"n{index + 1}")
    assert graph.reachable("n0", max_depth=2) == frozenset({"n1", "n2"})
    assert graph.reachable("n0", max_depth=1) == frozenset({"n1"})
    assert graph.reachable("n0", max_depth=0) == frozenset()
    assert graph.reachable("n0", max_depth=10) == frozenset({"n1", "n2", "n3", "n4", "n5"})


def test_reachable_on_missing_node_is_empty() -> None:
    graph = DependencyGraph()
    graph.add_edge("a", "b")
    assert graph.reachable("missing", max_depth=3) == frozenset()


def test_node_cap_raises() -> None:
    graph = DependencyGraph()
    for index in range(MAX_NODES):
        graph.add_node(f"n{index}")
    with pytest.raises(GraphLimitError):
        graph.add_node("overflow")


def test_edge_cap_raises() -> None:
    graph = DependencyGraph()
    size = 225
    added = 0
    with pytest.raises(GraphLimitError):
        for source in range(size):
            for target in range(size):
                if source == target:
                    continue
                graph.add_edge(f"n{source}", f"n{target}")
                added += 1
    assert added == MAX_EDGES


def test_has_cycle_detects_cycle() -> None:
    graph = DependencyGraph()
    graph.add_edge("a", "b")
    graph.add_edge("b", "c")
    assert graph.has_cycle() is False
    graph.add_edge("c", "a")
    assert graph.has_cycle() is True


def test_has_cycle_is_false_for_empty_graph() -> None:
    assert DependencyGraph().has_cycle() is False


def test_reachable_is_cycle_safe() -> None:
    graph = DependencyGraph()
    graph.add_edge("a", "b")
    graph.add_edge("b", "a")
    assert graph.reachable("a", max_depth=5) == frozenset({"b"})


def test_deep_chain_is_bounded_and_iterative() -> None:
    graph = DependencyGraph()
    depth = 5000
    for index in range(depth):
        graph.add_edge(f"n{index}", f"n{index + 1}")
    reached = graph.reachable("n0", max_depth=depth)
    assert len(reached) == depth
    assert graph.reachable("n0", max_depth=3) == frozenset({"n1", "n2", "n3"})


def test_from_statements_builds_dependency_edges() -> None:
    span = SourceSpan(start=0, end=1, line=1, column=1)
    statements = (
        ParsedStatement(
            kind="CREATE TABLE",
            identifiers=("public.orders",),
            dependencies=("public.users",),
            span=span,
            warnings=(),
        ),
        ParsedStatement(
            kind="CREATE INDEX",
            identifiers=("public.orders_idx",),
            dependencies=("public.orders",),
            span=span,
            warnings=(),
        ),
    )
    graph = DependencyGraph.from_statements(statements)
    assert graph.neighbors("public.orders") == frozenset({"public.users"})
    assert graph.neighbors("public.orders_idx") == frozenset({"public.orders"})
    assert graph.reachable("public.orders_idx", max_depth=5) == frozenset(
        {"public.orders", "public.users"}
    )
