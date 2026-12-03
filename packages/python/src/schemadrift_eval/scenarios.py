from __future__ import annotations

import argparse
import json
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

_UUID_NAMESPACE = UUID("0197f3b2-0000-4000-8000-0000000000aa")
_TENANT = UUID("0197f3b2-0000-4000-8000-0000000000d1")
_ANALYSIS = UUID("0197f3b2-0000-4000-8000-0000000000d2")
_CREATED_AT = datetime(2026, 12, 3, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class Scenario:
    id: str
    sql: str
    target_major: int
    expect_status: str | None
    expect_rule_ids: tuple[str, ...]
    evidence: tuple[dict[str, str], ...]


def load_scenarios(path: Path) -> list[Scenario]:
    scenarios: list[Scenario] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        raw = json.loads(line)
        scenarios.append(
            Scenario(
                id=str(raw["id"]),
                sql=str(raw["sql"]),
                target_major=int(raw.get("target_major", 18)),
                expect_status=raw.get("expect_status"),
                expect_rule_ids=tuple(raw.get("expect_rule_ids", [])),
                evidence=tuple(raw.get("evidence", [])),
            )
        )
    return scenarios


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
            source_ref={
                "commit": "0000000000000000000000000000000000000000",
                "path": str(entry.get("path", "unknown")),
            },
            observed_at=_CREATED_AT,
            source_version="scenario-fixture",
            content_hash=b"scenario" + bytes([index]),
            redacted_excerpt=None,
            structured_value={"identifier": identifier},
            validity=EvidenceValidity.VALID,
            created_at=_CREATED_AT,
        )
    return evidence


def run_scenario(scenario: Scenario) -> tuple[bool, list[str]]:
    failures: list[str] = []
    outcome = parse_migration(scenario.sql, target_major=scenario.target_major)
    if scenario.expect_status is not None and outcome.status.value != scenario.expect_status:
        failures.append(f"status={outcome.status.value} expected={scenario.expect_status}")
    graph = DependencyGraph.from_statements(outcome.statements)
    context = RuleContext(
        statements=outcome.statements,
        evidence=_evidence(scenario.evidence),
        graph=graph,
        target_major=scenario.target_major,
        rule_set_version=rules_module.RULE_VERSION,
    )
    findings = RuleEngine(rules=rules_module.RULES).run(context)
    rule_ids = sorted({finding.rule_id for finding in findings})
    if list(rule_ids) != sorted(scenario.expect_rule_ids):
        failures.append(f"rule_ids={rule_ids} expected={sorted(scenario.expect_rule_ids)}")
    return not failures, failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m schemadrift_eval.scenarios",
        description="Offline deterministic rule-engine scenario evaluation.",
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--fail-on-threshold", action="store_true")
    parser.add_argument("--threshold", type=float, default=1.0)
    args = parser.parse_args(argv)
    if not 0.0 <= args.threshold <= 1.0:
        print("--threshold must be between 0.0 and 1.0", file=sys.stderr)
        return 2
    try:
        scenarios = load_scenarios(args.dataset)
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot load dataset {args.dataset}: {exc}", file=sys.stderr)
        return 2
    if not scenarios:
        print(f"no scenarios found in {args.dataset}", file=sys.stderr)
        return 2
    failures_total = 0
    for scenario in scenarios:
        passed, failures = run_scenario(scenario)
        failures_total += 0 if passed else 1
        status = "PASS" if passed else "FAIL"
        detail = "" if passed else " :: " + "; ".join(failures)
        print(f"{status} {scenario.id}{detail}")
    total = len(scenarios)
    pass_rate = (total - failures_total) / total
    print(f"parser_version={PARSER_VERSION} rule_set_version={rules_module.RULE_VERSION}")
    print(
        f"scenarios={total} passed={total - failures_total} "
        f"failed={failures_total} pass_rate={pass_rate:.3f}"
    )
    if args.fail_on_threshold:
        return 0 if pass_rate >= args.threshold else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
