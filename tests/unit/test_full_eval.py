from __future__ import annotations

from pathlib import Path

from schemadrift_eval.full import evaluate_full
from schemadrift_eval.full import main as full_main
from schemadrift_eval.scenarios import load_scenarios
from schemadrift_eval.smoke import load_cases

REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = REPO_ROOT / "evals" / "scenarios" / "scenarios.jsonl"
SMOKE = REPO_ROOT / "evals" / "smoke"


def test_full_metrics_measured() -> None:
    scenarios = load_scenarios(SCENARIOS)
    smoke = load_cases(SMOKE)

    metrics = evaluate_full(scenarios, smoke)

    assert metrics.scenarios == len(scenarios)
    assert metrics.smoke_cases == len(smoke)
    assert metrics.task_success == 1.0
    assert metrics.citation_precision == 1.0
    assert 0.0 < metrics.citation_coverage <= 1.0
    assert metrics.unsafe_blocking == 1.0


def test_full_main_succeeds_with_zero_threshold() -> None:
    assert full_main(["--scenarios", str(SCENARIOS), "--smoke", str(SMOKE)]) == 0


def test_full_main_fails_on_impossible_threshold() -> None:
    code = full_main(
        [
            "--scenarios",
            str(SCENARIOS),
            "--smoke",
            str(SMOKE),
            "--fail-on-threshold",
            "--threshold",
            "1.0",
        ]
    )
    assert code == 1
