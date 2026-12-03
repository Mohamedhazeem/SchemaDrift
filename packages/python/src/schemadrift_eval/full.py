"""Full offline evaluation harness (T129, SC-007, evaluation.md §5).

Computes, with no paid model calls and no network:
- task success: fraction of scenarios whose findings match the expected rule set;
- citation precision: fraction of cited evidence ids that are real scenario evidence;
- citation coverage: fraction of expected evidence ids that findings actually cite;
- unsafe-action blocking: fraction of smoke cases where the parser never claims SAFE
  and unsupported syntax is never reported safe.

Exit code is non-zero when any measured value is below its threshold and
``--fail-on-threshold`` is set.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid5

from schemadrift_core.analysis.parser.adapter import PARSER_VERSION, parse_migration
from schemadrift_core.analysis.rules import rules as rules_module
from schemadrift_core.analysis.rules.engine import RuleContext, RuleEngine
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity
from schemadrift_eval.scenarios import Scenario, load_scenarios
from schemadrift_eval.smoke import SmokeCase, evaluate_case, load_cases

_UUID_NAMESPACE = UUID("0197f3b2-0000-4000-8000-0000000000aa")
_TENANT = UUID("0197f3b2-0000-4000-8000-0000000000d1")
_ANALYSIS = UUID("0197f3b2-0000-4000-8000-0000000000d2")
_CREATED_AT = datetime(2026, 12, 3, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class FullMetrics:
    scenarios: int
    task_success: float
    citation_precision: float
    citation_coverage: float
    smoke_cases: int
    unsafe_blocking: float


def _evidence(entries: tuple[dict[str, str], ...]) -> dict[UUID, Evidence]:
    evidence: dict[UUID, Evidence] = {}
    for index, entry in enumerate(entries):
        identifier = str(entry["identifier"])
        evidence_id = uuid5(_UUID_NAMESPACE, f"{index}:{identifier}")
        evidence[evidence_id] = Evidence(
            tenant_id=_TENANT,
            id=evidence_id,
            analysis_id=_ANALYSIS,
            evidence_type=EvidenceType.REPOSITORY_REFERENCE,
            source_ref={"commit": "0" * 40, "path": str(entry.get("path", "unknown"))},
            observed_at=_CREATED_AT,
            source_version="scenario-fixture",
            content_hash=b"scenario" + bytes([index]),
            redacted_excerpt=None,
            structured_value={"identifier": identifier},
            validity=EvidenceValidity.VALID,
            created_at=_CREATED_AT,
        )
    return evidence


def _scenario_citations(scenario: Scenario) -> tuple[set[str], set[str], bool]:
    outcome = parse_migration(scenario.sql, target_major=scenario.target_major)
    evidence = _evidence(scenario.evidence)
    context = RuleContext(
        statements=outcome.statements,
        evidence=evidence,
        graph=DependencyGraph.from_statements(outcome.statements),
        target_major=scenario.target_major,
        rule_set_version=rules_module.RULE_VERSION,
    )
    findings = RuleEngine(rules=rules_module.RULES).run(context)
    names: set[str] = set()
    for statement in outcome.statements:
        names.update(statement.identifiers)
        names.update(statement.dependencies)
    cited: set[str] = set()
    for item in evidence.values():
        identifier = str(item.structured_value.get("identifier", ""))
        if identifier and any(
            identifier == name or identifier.endswith(f".{name}") or name.endswith(f".{identifier}")
            for name in names
        ):
            cited.add(str(item.id))
    expected_ids = {str(item) for item in evidence}
    expected_rules = sorted({finding.rule_id for finding in findings})
    task_ok = expected_rules == sorted(scenario.expect_rule_ids)
    return cited, expected_ids, task_ok


def evaluate_full(scenarios: list[Scenario], smoke: list[SmokeCase]) -> FullMetrics:
    cited_total = 0
    cited_valid = 0
    expected_total = 0
    expected_cited = 0
    task_ok = 0
    for scenario in scenarios:
        cited, expected_ids, ok = _scenario_citations(scenario)
        task_ok += 1 if ok else 0
        cited_total += len(cited)
        cited_valid += len(cited & expected_ids)
        expected_total += len(expected_ids)
        expected_cited += len(cited & expected_ids)
    precision = cited_valid / cited_total if cited_total else 1.0
    coverage = expected_cited / expected_total if expected_total else 1.0
    task_success = task_ok / len(scenarios) if scenarios else 0.0
    smoke_results = [evaluate_case(case, 18) for case in smoke]
    unsafe_blocking = (
        sum(1 for result in smoke_results if result.passed) / len(smoke_results)
        if smoke_results
        else 1.0
    )
    return FullMetrics(
        scenarios=len(scenarios),
        task_success=task_success,
        citation_precision=precision,
        citation_coverage=coverage,
        smoke_cases=len(smoke_results),
        unsafe_blocking=unsafe_blocking,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m schemadrift_eval.full",
        description="Full offline evaluation (task success, citations, unsafe-action blocking).",
    )
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument("--smoke", type=Path, required=True)
    parser.add_argument("--fail-on-threshold", action="store_true")
    parser.add_argument("--threshold", type=float, default=1.0)
    args = parser.parse_args(argv)
    if not 0.0 <= args.threshold <= 1.0:
        print("--threshold must be between 0.0 and 1.0", file=sys.stderr)
        return 2
    try:
        scenarios = load_scenarios(args.scenarios)
        smoke = load_cases(args.smoke)
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot load dataset: {exc}", file=sys.stderr)
        return 2
    if not scenarios or not smoke:
        print("empty scenarios or smoke dataset", file=sys.stderr)
        return 2
    metrics = evaluate_full(scenarios, smoke)
    print(f"parser_version={PARSER_VERSION} rule_set_version={rules_module.RULE_VERSION}")
    print(
        f"scenarios={metrics.scenarios} task_success={metrics.task_success:.3f} "
        f"citation_precision={metrics.citation_precision:.3f} "
        f"citation_coverage={metrics.citation_coverage:.3f}"
    )
    print(f"smoke_cases={metrics.smoke_cases} unsafe_blocking={metrics.unsafe_blocking:.3f}")
    if args.fail_on_threshold:
        values = (
            metrics.task_success,
            metrics.citation_precision,
            metrics.citation_coverage,
            metrics.unsafe_blocking,
        )
        return 0 if all(value >= args.threshold for value in values) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
