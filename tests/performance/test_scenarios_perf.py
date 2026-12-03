from __future__ import annotations

import time
from pathlib import Path

from schemadrift_core.analysis.parser.adapter import parse_migration
from schemadrift_core.analysis.rules import rules as rules_module
from schemadrift_core.analysis.rules.engine import RuleContext, RuleEngine
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_eval.scenarios import load_scenarios

ITERATIONS = 50
SCENARIOS_FILE = Path(__file__).resolve().parents[2] / "evals" / "scenarios" / "scenarios.jsonl"


def test_full_pipeline_p95_smoke_budget() -> None:
    scenarios = load_scenarios(SCENARIOS_FILE)
    assert scenarios
    latencies: list[float] = []
    for _ in range(ITERATIONS):
        for scenario in scenarios:
            start = time.perf_counter()
            outcome = parse_migration(scenario.sql, target_major=18)
            graph = DependencyGraph.from_statements(outcome.statements)
            RuleEngine(rules=rules_module.RULES).run(
                RuleContext(
                    statements=outcome.statements,
                    evidence={},
                    graph=graph,
                    target_major=18,
                    rule_set_version=rules_module.RULE_VERSION,
                )
            )
            latencies.append(time.perf_counter() - start)
    latencies.sort()
    n = len(latencies)
    p50 = latencies[n // 2]
    p95 = latencies[int(n * 0.95)]
    print(
        f"\npipeline_smoke n={n} p50={p50 * 1000:.2f}ms p95={p95 * 1000:.2f}ms model_cost_usd=0.0"
    )
    assert p95 < 2.0, f"pipeline p95 {p95:.3f}s exceeds smoke budget"
