from __future__ import annotations

import json
import re
from typing import Any

from schemadrift.application.pr import DraftPullRequestArtifacts, generate_draft_pr
from schemadrift_core.analysis.proposal import (
    MigrationProposal,
    ProposalStage,
    RecoveryMode,
)

_ANALYSIS_ID = "0197f3b2-0000-4000-8000-000000000001"
_FINDING_ID = "0197f3b2-0000-4000-8000-000000000002"
_EVIDENCE_ID = "0197f3b2-0000-4000-8000-000000000003"
_HASH = "a" * 64

_BRANCH_RE = re.compile(r"^schemadrift/draft-[a-z0-9-]+$")
_SECRET_PATTERNS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "dsn",
    "postgres://",
    "postgresql://",
    "ghp_",
    "github_pat_",
    "akiai",
    "begin private key",
    "bearer ",
)
_REQUIRED_CHECKS = ("lint", "test", "migration-check")


def _stage_bytes(stage: ProposalStage) -> bytes:
    payload = {
        "order": stage.order,
        "name": stage.name,
        "description": stage.description,
        "compatibility": list(stage.compatibility),
        "validation": list(stage.validation),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def _proposal() -> MigrationProposal:
    return MigrationProposal(
        stages=(
            ProposalStage(
                order=1,
                name="expand",
                description="Apply additive, backward-compatible changes only.",
                compatibility=("old and new application versions both work",),
                validation=("confirm the expanded schema applies on a sandbox",),
            ),
            ProposalStage(
                order=2,
                name="contract",
                description="Remove the old structure only after validation passes.",
                compatibility=("no remaining reader depends on the old structure",),
                validation=("confirm zero references remain in the snapshot",),
            ),
        ),
        compatibility_window="Both versions run against the expanded schema until contract.",
        dual_read_write=("write to both the old and the new structure",),
        backfill=("run backfill in bounded batches",),
        cleanup=("remove dual-write paths once verified",),
        risks=("recovery requires a verified backup",),
        recovery=RecoveryMode.REVERSIBLE,
        rollback_note="Recovery is a manual, reviewed action; nothing runs automatically.",
    )


def _report(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "analysis_id": _ANALYSIS_ID,
        "status": "complete",
        "summary": {"findings": 1, "critical": 0, "overall_risk": "high"},
        "overall_risk": "high",
        "findings": [
            {
                "id": _FINDING_ID,
                "rule_id": "DROP_COLUMN_REFERENCED",
                "title": "Dropped column is referenced",
                "severity": "high",
                "confidence": "high",
                "status": "confirmed",
                "summary": "Column is read by application code.",
                "evidence_ids": [_EVIDENCE_ID],
                "reversibility": "backup_restore_required",
            }
        ],
        "evidence": [
            {
                "id": _EVIDENCE_ID,
                "evidence_type": "repository_reference",
                "validity": "valid",
            }
        ],
        "coverage": {"repository": "full"},
        "limitations": ["No telemetry extension available."],
        "snapshot_ids": {"repository_commit": "deadbeef"},
        "proposed_plan": None,
        "sandbox_results": None,
        "approval_history": [],
        "audit_refs": ["audit-1"],
        "content_hash": _HASH,
    }
    report.update(overrides)
    return report


def _generate(report: dict[str, Any] | None = None) -> DraftPullRequestArtifacts:
    return generate_draft_pr(
        report or _report(),
        _proposal(),
        repo="acme/widgets",
        base_branch="main",
    )


def test_branch_name_matches_contract_pattern() -> None:
    artifacts = _generate()
    assert _BRANCH_RE.match(artifacts.branch_name), artifacts.branch_name


def test_branch_name_is_stable_and_deterministic() -> None:
    first = _generate()
    second = _generate()
    assert first.branch_name == second.branch_name
    assert first == second


def test_branch_slug_survives_unusual_analysis_id() -> None:
    artifacts = _generate(_report(analysis_id="ABC 123/../Weird ID"))
    assert _BRANCH_RE.match(artifacts.branch_name), artifacts.branch_name


def test_title_is_non_empty() -> None:
    artifacts = _generate()
    assert isinstance(artifacts.title, str)
    assert artifacts.title.strip()


def test_body_mentions_draft_and_not_merged() -> None:
    body = _generate().body.lower()
    assert "draft" in body
    assert "not merged" in body or "not-merged" in body


def test_body_references_report_and_evidence() -> None:
    artifacts = _generate()
    assert _ANALYSIS_ID in artifacts.body
    assert _EVIDENCE_ID in artifacts.body
    assert "acme/widgets" in artifacts.body
    assert "main" in artifacts.body


def test_migration_sql_is_bytes_with_original_statement_bytes() -> None:
    artifacts = _generate()
    assert isinstance(artifacts.migration_sql, bytes)
    expected = b"\n".join(_stage_bytes(stage) for stage in _proposal().stages)
    assert artifacts.migration_sql == expected
    for stage in _proposal().stages:
        assert _stage_bytes(stage) in artifacts.migration_sql


def test_files_include_migration_readme_and_ci_workflow() -> None:
    paths = [path for path, _ in _generate().files]
    assert "migration.sql" in paths
    assert any(path.endswith("README.md") for path in paths)
    assert any("workflow" in path or path.endswith("ci.yml") for path in paths)


def test_files_payloads_match_top_level_artifacts() -> None:
    artifacts = _generate()
    mapping = dict(artifacts.files)
    assert mapping["migration.sql"] == artifacts.migration_sql
    readme_path = next(path for path, _ in artifacts.files if path.endswith("README.md"))
    ci_path = next(
        path for path, _ in artifacts.files if "workflow" in path or path.endswith("ci.yml")
    )
    assert mapping[readme_path] == artifacts.readme.encode("utf-8")
    assert mapping[ci_path] == artifacts.ci_workflow.encode("utf-8")


def test_readme_includes_summary_findings_evidence_and_banner() -> None:
    readme = _generate().readme
    assert "DRAFT — not merged; requires human review" in readme
    assert _ANALYSIS_ID in readme
    assert _FINDING_ID in readme
    assert _EVIDENCE_ID in readme
    assert "DROP_COLUMN_REFERENCED" in readme
    assert "high" in readme


def test_ci_workflow_has_required_checks() -> None:
    ci = _generate().ci_workflow
    for check in _REQUIRED_CHECKS:
        assert check in ci, check


def test_ci_workflow_contains_no_secret_patterns() -> None:
    ci = _generate().ci_workflow.lower()
    for pattern in _SECRET_PATTERNS:
        assert pattern not in ci, pattern


def test_artifacts_contain_no_dsn_or_secret_markers() -> None:
    artifacts = _generate()
    blobs = {
        "branch": artifacts.branch_name,
        "title": artifacts.title,
        "body": artifacts.body,
        "readme": artifacts.readme,
        "ci": artifacts.ci_workflow,
    }
    for name, text in blobs.items():
        lowered = text.lower()
        assert "://" not in lowered, name
        for pattern in _SECRET_PATTERNS:
            assert pattern not in lowered, f"{name}: {pattern}"


def test_draft_intent_present_in_body_and_readme() -> None:
    artifacts = _generate()
    assert "draft" in artifacts.body.lower()
    assert "requires human review" in artifacts.readme
    assert "requires human review" in artifacts.body.lower()
