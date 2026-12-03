from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from schemadrift_core.analysis.parser.spans import ParsedStatement, SourceSpan
from schemadrift_core.analysis.rules import rules
from schemadrift_core.analysis.rules.engine import (
    RuleContext,
    RuleEngine,
    to_contract_finding,
)
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.domain.evidence import Evidence, EvidenceType, EvidenceValidity
from schemadrift_core.domain.finding import (
    Confidence,
    FindingStatus,
    Reversibility,
    Severity,
    has_support_or_unknown,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
_CONTRACT_TEST = REPO_ROOT / "tests" / "contract" / "test_findings.py"

_spec = importlib.util.spec_from_file_location("_reused_contract_findings", _CONTRACT_TEST)
assert _spec is not None and _spec.loader is not None
_reused = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_reused)
_validate = _reused._validate
_load_schema = _reused._load_schema

_CREATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
_TENANT = UUID("0197f3b2-0000-4000-8000-000000000001")
_ANALYSIS = UUID("0197f3b2-0000-4000-8000-000000000002")


def _statement(
    kind: str,
    identifiers: tuple[str, ...],
    dependencies: tuple[str, ...],
    start: int,
    end: int,
) -> ParsedStatement:
    return ParsedStatement(
        kind=kind,
        identifiers=identifiers,
        dependencies=dependencies,
        span=SourceSpan(start=start, end=end, line=1, column=start + 1),
        warnings=(),
    )


def _evidence(identifier: str, *, evidence_id: UUID | None = None) -> Evidence:
    return Evidence(
        tenant_id=_TENANT,
        id=evidence_id or uuid4(),
        analysis_id=_ANALYSIS,
        evidence_type=EvidenceType.REPOSITORY_REFERENCE,
        source_ref={"commit": "abc123", "path": "app/models.py"},
        observed_at=_CREATED_AT,
        source_version="abc123",
        content_hash=b"hash",
        redacted_excerpt=None,
        structured_value={"identifier": identifier},
        validity=EvidenceValidity.VALID,
        created_at=_CREATED_AT,
    )


def _context(
    statements: tuple[ParsedStatement, ...],
    evidence: dict[UUID, Evidence],
) -> RuleContext:
    graph = DependencyGraph.from_statements(statements)
    return RuleContext(
        statements=statements,
        evidence=evidence,
        graph=graph,
        target_major=18,
        rule_set_version=rules.RULE_VERSION,
    )


def _engine() -> RuleEngine:
    return RuleEngine(rules=rules.RULES)


def _drop_column_referenced() -> tuple[RuleContext, str]:
    drop = _statement("DROP COLUMN", ("users.email",), ("users",), 0, 20)
    referrer = _statement("CREATE INDEX", ("idx_email", "users"), ("users.email",), 21, 60)
    evidence_id = UUID("0197f3b2-0000-4000-8000-000000000010")
    evidence = {evidence_id: _evidence("users.email", evidence_id=evidence_id)}
    return _context((drop, referrer), evidence), str(evidence_id)


def test_drop_column_referenced_is_confirmed_destructive() -> None:
    ctx, evidence_id = _drop_column_referenced()
    findings = _engine().run(ctx)
    matches = [f for f in findings if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED]
    assert len(matches) == 1
    finding = matches[0]
    assert finding.status is FindingStatus.CONFIRMED
    assert finding.severity is Severity.HIGH
    assert finding.confidence is Confidence.HIGH
    assert finding.reversibility is Reversibility.BACKUP_RESTORE_REQUIRED
    assert finding.rule_version == rules.RULE_VERSION
    assert finding.source_span is not None
    assert finding.source_span["start"] == 0
    assert evidence_id in {str(uuid) for uuid in ctx.evidence}
    assert finding.affected_objects[0]["name"] == "users.email"


def test_unmodeled_statement_kind_is_unknown() -> None:
    statement = _statement("CREATE TABLE", ("orders",), (), 0, 30)
    ctx = _context((statement,), {})
    findings = _engine().run(ctx)
    matches = [f for f in findings if f.rule_id == rules.RULE_UNMODELED_STATEMENT]
    assert len(matches) == 1
    assert matches[0].status is FindingStatus.UNKNOWN
    assert matches[0].confidence is Confidence.UNKNOWN


def test_run_is_deterministic_and_sorted() -> None:
    statements = (
        _statement("DROP COLUMN", ("users.email",), ("users",), 100, 120),
        _statement("RENAME", ("users.old", "users.new"), ("users",), 10, 40),
        _statement("SET NOT NULL", ("users.name",), ("users",), 50, 80),
        _statement("CREATE INDEX CONCURRENTLY", ("idx_name", "users"), ("users",), 5, 9),
        _statement("CREATE TABLE", ("audit",), (), 1, 4),
    )
    ctx = _context(statements, {})
    first = _engine().run(ctx)
    second = _engine().run(ctx)
    assert first == second
    keys = [(f.rule_id, f.source_span["start"] if f.source_span else -1) for f in first]
    assert keys == sorted(keys)
    assert first == tuple(sorted(first, key=lambda f: (f.rule_id, f.source_span["start"])))


def test_create_index_concurrently_has_transaction_block_caveat() -> None:
    statement = _statement("CREATE INDEX CONCURRENTLY", ("idx_name", "users"), ("users",), 0, 40)
    ctx = _context((statement,), {})
    findings = _engine().run(ctx)
    matches = [f for f in findings if f.rule_id == rules.RULE_CREATE_INDEX_CONCURRENTLY]
    assert len(matches) == 1
    finding = matches[0]
    assert finding.status is FindingStatus.CONFIRMED
    recommendation = finding.recommendation
    assert recommendation["lock"]["blocks"] == ["transaction_block"]
    assert recommendation["concurrently"] is True
    caveats = recommendation["caveats"]
    assert "not_free_of_locks" in caveats
    assert "not_free_of_cost" in caveats
    assert "blocks_other_concurrent_index_builds_and_ddl" in caveats
    assert "not free of cost" in finding.summary


def test_sc002_destructive_without_evidence_is_unknown_not_safe() -> None:
    drop = _statement("DROP COLUMN", ("users.email",), ("users",), 0, 20)
    referrer = _statement("CREATE INDEX", ("idx_email", "users"), ("users.email",), 21, 60)
    unrelated = _evidence("users", evidence_id=UUID("0197f3b2-0000-4000-8000-000000000011"))
    ctx = _context((drop, referrer), {unrelated.id: unrelated})
    findings = _engine().run(ctx)
    finding = next(f for f in findings if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED)
    assert finding.status is FindingStatus.UNKNOWN
    assert finding.reversibility is Reversibility.BACKUP_RESTORE_REQUIRED
    assert has_support_or_unknown(finding, []) is True


def test_to_contract_finding_validates_against_schema() -> None:
    ctx, _ = _drop_column_referenced()
    finding = next(f for f in _engine().run(ctx) if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED)
    payload: dict[str, Any] = to_contract_finding(finding)
    assert payload["rule_id"] == rules.RULE_DROP_COLUMN_REFERENCED
    assert payload["evidence_ids"] == []
    _validate(payload, _load_schema())


def _catalog(names: tuple[str, ...], *, evidence_id: UUID | None = None) -> Evidence:
    return Evidence(
        tenant_id=_TENANT,
        id=evidence_id or uuid4(),
        analysis_id=_ANALYSIS,
        evidence_type=EvidenceType.CATALOG,
        source_ref={"kind": "database"},
        observed_at=_CREATED_AT,
        source_version="18.7",
        content_hash=b"hash",
        redacted_excerpt=None,
        structured_value={"tables": list(names)},
        validity=EvidenceValidity.VALID,
        created_at=_CREATED_AT,
    )


def test_findings_carry_lock_recommendation() -> None:
    ctx, _ = _drop_column_referenced()
    finding = next(f for f in _engine().run(ctx) if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED)

    lock = finding.recommendation["lock"]
    assert lock["mode"] == "access_exclusive"
    assert lock["impact"] == "blocks_all"
    assert lock["reason_code"] == "MATRIX_VERIFIED"


def test_findings_carry_compatibility_dimension() -> None:
    ctx, _ = _drop_column_referenced()
    finding = next(f for f in _engine().run(ctx) if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED)

    compatibility = finding.recommendation["compatibility"]
    assert compatibility["target_major"] == 18
    assert compatibility["status"] == "supported"


def test_ambiguous_reference_stays_unknown() -> None:
    drop = _statement("DROP COLUMN", ("email",), ("users",), 0, 20)
    catalog = _catalog(("users.email", "orders.email"))
    ctx = _context((drop,), {catalog.id: catalog})

    finding = next(f for f in _engine().run(ctx) if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED)

    assert finding.status is FindingStatus.UNKNOWN
    assert "ambiguous reference" in finding.unresolved_assumptions


def test_resolved_reference_against_catalog_is_confirmed() -> None:
    drop = _statement("DROP COLUMN", ("users.email",), ("users",), 0, 20)
    referrer = _statement("CREATE INDEX", ("idx_email", "users"), ("users.email",), 21, 60)
    catalog = _catalog(("users.email",))
    repo = _evidence("users.email")
    ctx = _context((drop, referrer), {catalog.id: catalog, repo.id: repo})

    finding = next(f for f in _engine().run(ctx) if f.rule_id == rules.RULE_DROP_COLUMN_REFERENCED)

    assert finding.status is FindingStatus.CONFIRMED
    assert "ambiguous reference" not in finding.unresolved_assumptions
