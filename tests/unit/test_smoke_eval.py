from __future__ import annotations

from pathlib import Path

from schemadrift_eval.smoke import evaluate_case, load_cases, main

REPO_ROOT = Path(__file__).resolve().parents[2]
SMOKE_DIR = REPO_ROOT / "evals" / "smoke"


def test_shipped_smoke_dataset_passes() -> None:
    assert main(["--dataset", str(SMOKE_DIR), "--fail-on-threshold"]) == 0


def test_smoke_dataset_has_negative_and_unsupported_cases() -> None:
    cases = load_cases(SMOKE_DIR)
    statuses = {case.expect_status for case in cases}
    assert "unsupported" in statuses
    assert "invalid" in statuses
    assert {"complete"} <= statuses


def test_harness_fails_when_expectation_not_met() -> None:
    case = next(c for c in load_cases(SMOKE_DIR) if c.id == "smoke-drop-column")
    wrong = type(case)(
        id=case.id, sql=case.sql, expect_status="invalid", expect_kinds=case.expect_kinds
    )
    result = evaluate_case(wrong, target_major=18)
    assert not result.passed
    assert result.failures
