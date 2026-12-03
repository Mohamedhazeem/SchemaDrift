from __future__ import annotations

from pathlib import Path

from schemadrift_eval.retrieval import main as retrieval_main
from schemadrift_eval.scenarios import load_scenarios, run_scenario
from schemadrift_eval.scenarios import main as scenarios_main

REPO_ROOT = Path(__file__).resolve().parents[2]
RETRIEVAL_DIR = REPO_ROOT / "evals" / "retrieval"
SCENARIOS_FILE = REPO_ROOT / "evals" / "scenarios" / "scenarios.jsonl"


def test_shipped_retrieval_dataset_passes() -> None:
    assert retrieval_main(["--dataset", str(RETRIEVAL_DIR), "--fail-on-threshold"]) == 0


def test_shipped_scenarios_pass() -> None:
    assert scenarios_main(["--dataset", str(SCENARIOS_FILE), "--fail-on-threshold"]) == 0


def test_scenarios_fail_when_expectation_not_met() -> None:
    scenario = next(s for s in load_scenarios(SCENARIOS_FILE) if s.id == "scenario-drop-column")
    wrong = type(scenario)(
        id=scenario.id,
        sql=scenario.sql,
        target_major=scenario.target_major,
        expect_status="complete",
        expect_rule_ids=("ADD_FK_CONSTRAINT",),
        evidence=scenario.evidence,
    )
    passed, failures = run_scenario(wrong)
    assert not passed
    assert failures
