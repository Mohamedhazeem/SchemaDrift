from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from schemadrift_core.analysis.proposal import (
    MigrationProposal,
    ProposalStage,
    RecoveryMode,
    generate_proposal,
)
from schemadrift_core.analysis.rules.graph import DependencyGraph
from schemadrift_core.domain.finding import (
    Confidence,
    Finding,
    FindingStatus,
    Reversibility,
    Severity,
)

_CREATED_AT = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
_FORBIDDEN_TOKENS = ("ALTER", "DROP", "CREATE", "SQL")
_EXPECTED_STAGES = ["expand", "dual-write", "backfill", "validate", "contract", "cleanup"]


def _finding(
    *,
    title: str,
    reversibility: Reversibility,
    status: FindingStatus = FindingStatus.CONFIRMED,
    rule_id: str = "destructive.drop_column",
) -> Finding:
    return Finding(
        tenant_id=uuid4(),
        id=uuid4(),
        analysis_id=uuid4(),
        rule_id=rule_id,
        rule_version="rules-2.1",
        title=title,
        severity=Severity.HIGH,
        confidence=Confidence.HIGH,
        status=status,
        summary="summary",
        affected_objects=({"kind": "column", "name": "users.email"},),
        source_span={"start": 0, "end": 10},
        recommendation={"strategy": "expand_contract"},
        reversibility=reversibility,
        unresolved_assumptions=(),
        created_at=_CREATED_AT,
    )


def test_stages_are_ordered_expand_contract() -> None:
    proposal = generate_proposal((), DependencyGraph(), target_major=18)
    assert isinstance(proposal, MigrationProposal)
    assert [stage.name for stage in proposal.stages] == _EXPECTED_STAGES
    orders = [stage.order for stage in proposal.stages]
    assert orders == sorted(orders)
    assert len(set(orders)) == len(orders)
    assert all(isinstance(stage, ProposalStage) for stage in proposal.stages)


def test_stage_fields_are_populated() -> None:
    proposal = generate_proposal((), DependencyGraph(), target_major=18)
    for stage in proposal.stages:
        assert stage.description
        assert stage.compatibility
        assert stage.validation
        assert all(isinstance(item, str) and item for item in stage.compatibility)
        assert all(isinstance(item, str) and item for item in stage.validation)


def test_rollback_note_contains_no_sql_or_ddl() -> None:
    findings = (
        _finding(
            title="Drop referenced column", reversibility=Reversibility.BACKUP_RESTORE_REQUIRED
        ),
        _finding(title="Rewrite column type", reversibility=Reversibility.FORWARD_FIX_ONLY),
    )
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    upper = proposal.rollback_note.upper()
    for token in _FORBIDDEN_TOKENS:
        assert token not in upper


def test_rollback_note_is_prose_only() -> None:
    proposal = generate_proposal((), DependencyGraph(), target_major=18)
    assert proposal.rollback_note
    assert ";" not in proposal.rollback_note
    assert "--" not in proposal.rollback_note


def test_recovery_backup_restore_required_maps_to_backup_restore() -> None:
    findings = (
        _finding(
            title="Drop referenced column", reversibility=Reversibility.BACKUP_RESTORE_REQUIRED
        ),
    )
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    assert proposal.recovery is RecoveryMode.BACKUP_RESTORE


def test_recovery_forward_fix_maps_to_forward_fix() -> None:
    findings = (
        _finding(title="Rewrite column type", reversibility=Reversibility.FORWARD_FIX_ONLY),
    )
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    assert proposal.recovery is RecoveryMode.FORWARD_FIX


def test_recovery_all_reversible_maps_to_reversible() -> None:
    findings = (_finding(title="Add index", reversibility=Reversibility.REVERSIBLE),)
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    assert proposal.recovery is RecoveryMode.REVERSIBLE


def test_recovery_takes_most_conservative_reversibility() -> None:
    findings = (
        _finding(title="Add index", reversibility=Reversibility.REVERSIBLE, rule_id="index.add"),
        _finding(
            title="Drop referenced column", reversibility=Reversibility.BACKUP_RESTORE_REQUIRED
        ),
    )
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    assert proposal.recovery is RecoveryMode.BACKUP_RESTORE


def test_destructive_without_evidence_is_unknown_risk_not_safe() -> None:
    findings = (
        _finding(
            title="Drop referenced column",
            reversibility=Reversibility.BACKUP_RESTORE_REQUIRED,
            status=FindingStatus.UNKNOWN,
        ),
    )
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    assert any("unknown" in risk.lower() for risk in proposal.risks)
    assert proposal.recovery is not RecoveryMode.REVERSIBLE


def test_confirmed_destructive_surfaces_risk_not_unknown() -> None:
    findings = (
        _finding(
            title="Drop referenced column", reversibility=Reversibility.BACKUP_RESTORE_REQUIRED
        ),
    )
    proposal = generate_proposal(findings, DependencyGraph(), target_major=18)
    assert proposal.risks
    assert not any("unknown" in risk.lower() for risk in proposal.risks)


def test_empty_findings_is_minimal_safe_reversible() -> None:
    proposal = generate_proposal((), DependencyGraph(), target_major=18)
    assert isinstance(proposal, MigrationProposal)
    assert proposal.recovery is RecoveryMode.REVERSIBLE
    assert proposal.risks == ()
    assert proposal.stages


def test_compatibility_window_mentions_target_major() -> None:
    proposal = generate_proposal((), DependencyGraph(), target_major=15)
    assert "15" in proposal.compatibility_window


def test_proposal_is_immutable() -> None:
    proposal = generate_proposal((), DependencyGraph(), target_major=18)
    with pytest.raises(FrozenInstanceError):
        proposal.recovery = RecoveryMode.BACKUP_RESTORE  # type: ignore[misc]
