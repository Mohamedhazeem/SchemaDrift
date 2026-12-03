from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field

from schemadrift_core.analysis.parser.spans import ParsedStatement

MAX_NODES = 10_000
MAX_EDGES = 50_000


class GraphLimitError(ValueError):
    pass


@dataclass(slots=True)
class DependencyGraph:
    _adjacency: dict[str, set[str]] = field(default_factory=dict)
    _node_count: int = 0
    _edge_count: int = 0

    def add_node(self, node: str) -> None:
        if node in self._adjacency:
            return
        if self._node_count >= MAX_NODES:
            raise GraphLimitError(f"node limit of {MAX_NODES} exceeded")
        self._adjacency[node] = set()
        self._node_count += 1

    def add_edge(self, source: str, target: str) -> None:
        self.add_node(source)
        self.add_node(target)
        if target in self._adjacency[source]:
            return
        if self._edge_count >= MAX_EDGES:
            raise GraphLimitError(f"edge limit of {MAX_EDGES} exceeded")
        self._adjacency[source].add(target)
        self._edge_count += 1

    def neighbors(self, node: str) -> frozenset[str]:
        return frozenset(self._adjacency.get(node, ()))

    def reachable(self, start: str, *, max_depth: int) -> frozenset[str]:
        if start not in self._adjacency or max_depth <= 0:
            return frozenset()
        reached: set[str] = set()
        visited: set[str] = {start}
        queue: deque[tuple[str, int]] = deque([(start, 0)])
        while queue:
            node, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for neighbor in self._adjacency[node]:
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                reached.add(neighbor)
                queue.append((neighbor, depth + 1))
        return frozenset(reached)

    def has_cycle(self) -> bool:
        in_degree: dict[str, int] = {node: 0 for node in self._adjacency}
        for targets in self._adjacency.values():
            for target in targets:
                in_degree[target] += 1
        queue: deque[str] = deque(node for node, degree in in_degree.items() if degree == 0)
        visited = 0
        while queue:
            node = queue.popleft()
            visited += 1
            for target in self._adjacency[node]:
                in_degree[target] -= 1
                if in_degree[target] == 0:
                    queue.append(target)
        return visited != len(self._adjacency)

    @classmethod
    def from_statements(cls, statements: Iterable[ParsedStatement]) -> DependencyGraph:
        graph = cls()
        for statement in statements:
            for identifier in statement.identifiers:
                graph.add_node(identifier)
            for dependency in statement.dependencies:
                graph.add_node(dependency)
            for identifier in statement.identifiers:
                for dependency in statement.dependencies:
                    graph.add_edge(identifier, dependency)
        return graph


__all__ = [
    "MAX_EDGES",
    "MAX_NODES",
    "DependencyGraph",
    "GraphLimitError",
]
