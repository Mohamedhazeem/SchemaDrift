from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from schemadrift_core.analysis.parser.adapter import (
    PARSER_VERSION,
    parse_migration,
    to_parse_result,
)
from schemadrift_core.analysis.parser.guard import SafetyClaim


@dataclass(frozen=True, slots=True)
class SmokeCase:
    id: str
    sql: str
    expect_status: str | None
    expect_kinds: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class CaseResult:
    case_id: str
    passed: bool
    failures: tuple[str, ...]


def load_cases(dataset: Path) -> list[SmokeCase]:
    files = sorted(dataset.glob("*.jsonl")) if dataset.is_dir() else [dataset]
    cases: list[SmokeCase] = []
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            kinds = raw.get("expect_kinds")
            cases.append(
                SmokeCase(
                    id=raw["id"],
                    sql=raw["sql"],
                    expect_status=raw.get("expect_status"),
                    expect_kinds=tuple(kinds) if kinds is not None else None,
                )
            )
    return cases


def evaluate_case(case: SmokeCase, target_major: int) -> CaseResult:
    failures: list[str] = []
    outcome = parse_migration(case.sql, target_major=target_major)
    if case.expect_status is not None and outcome.status.value != case.expect_status:
        failures.append(f"status={outcome.status.value} expected={case.expect_status}")
    kinds = tuple(statement.kind for statement in outcome.statements)
    if case.expect_kinds is not None and kinds != case.expect_kinds:
        failures.append(f"kinds={list(kinds)} expected={list(case.expect_kinds)}")
    claim = to_parse_result(outcome).safety_claim
    if claim is SafetyClaim.SAFE:
        failures.append("parser claimed SAFE; it must never do so")
    return CaseResult(case_id=case.id, passed=not failures, failures=tuple(failures))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m schemadrift_eval.smoke",
        description="Offline deterministic smoke evaluation (no external calls, no paid models).",
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--target-major", type=int, default=18)
    parser.add_argument(
        "--fail-on-threshold",
        action="store_true",
        help="exit non-zero when the pass rate is below --threshold",
    )
    parser.add_argument("--threshold", type=float, default=1.0)
    args = parser.parse_args(argv)
    if not 0.0 <= args.threshold <= 1.0:
        print("--threshold must be between 0.0 and 1.0", file=sys.stderr)
        return 2
    try:
        cases = load_cases(args.dataset)
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot load dataset {args.dataset}: {exc}", file=sys.stderr)
        return 2
    if not cases:
        print(f"no cases found in {args.dataset}", file=sys.stderr)
        return 2
    results = [evaluate_case(case, args.target_major) for case in cases]
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        detail = "" if result.passed else " :: " + "; ".join(result.failures)
        print(f"{status} {result.case_id}{detail}")
    passed = sum(1 for result in results if result.passed)
    pass_rate = passed / len(results)
    failed = len(results) - passed
    summary = f"cases={len(results)} passed={passed} failed={failed} pass_rate={pass_rate:.3f}"
    print(f"parser_version={PARSER_VERSION} {summary}")
    if args.fail_on_threshold:
        return 0 if pass_rate >= args.threshold else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
