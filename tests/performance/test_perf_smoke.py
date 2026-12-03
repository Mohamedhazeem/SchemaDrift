from __future__ import annotations

import time
from pathlib import Path

from schemadrift_core.analysis.parser.adapter import parse_migration
from schemadrift_eval.smoke import load_cases

ITERATIONS = 50
SMOKE_DIR = Path(__file__).resolve().parents[2] / "evals" / "smoke"


def test_parser_p95_smoke_budget() -> None:
    cases = load_cases(SMOKE_DIR)
    assert cases, "smoke dataset must not be empty"
    latencies: list[float] = []
    for _ in range(ITERATIONS):
        for case in cases:
            start = time.perf_counter()
            parse_migration(case.sql, target_major=18)
            latencies.append(time.perf_counter() - start)
    latencies.sort()
    n = len(latencies)
    p50 = latencies[n // 2]
    p95 = latencies[int(n * 0.95)]
    p99 = latencies[int(n * 0.99)]
    print(
        f"\nparser_smoke n={n} p50={p50 * 1000:.2f}ms p95={p95 * 1000:.2f}ms p99={p99 * 1000:.2f}ms"
    )
    assert p95 < 2.0, f"parser p95 {p95:.3f}s exceeds smoke budget"


def test_parser_is_deterministic_across_runs() -> None:
    cases = load_cases(SMOKE_DIR)
    for case in cases:
        first = parse_migration(case.sql, target_major=18)
        second = parse_migration(case.sql, target_major=18)
        assert first == second
