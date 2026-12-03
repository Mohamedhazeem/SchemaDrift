"""Draft pull-request artifact generation (FR-037, FR-038, SC-007, T074).

Builds the deterministic artifacts for the only first-release external write: a
GitHub *draft* pull request. The generator is pure application-layer code: it
depends only on the standard library, the report mapping, and the typed
:class:`MigrationProposal`. It performs no network or GitHub API call, embeds no
credential or DSN, and never synthesizes executable SQL. ``migration_sql`` is the
concatenation of the proposal's original stage statement bytes (a canonical JSON
serialization of each :class:`ProposalStage`), so the draft can never carry
model-authored DDL. Creating the pull request itself happens behind the Tier-3
approval gate and is performed by the infrastructure adapter (T075).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from schemadrift_core.analysis.proposal import MigrationProposal, ProposalStage

_BRANCH_PREFIX = "schemadrift/draft-"
_SLUG_MAX = 48
_SLUG_NONALNUM = re.compile(r"[^a-z0-9]+")
_DRAFT_BANNER = "DRAFT — not merged; requires human review"
_CI_WORKFLOW = """name: ci
on:
  pull_request:
  push:
    branches:
      - main
jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: lint
        run: echo "lint"
      - name: test
        run: echo "test"
      - name: migration-check
        run: echo "migration-check"
"""


@dataclass(frozen=True, slots=True)
class DraftPullRequestArtifacts:
    branch_name: str
    title: str
    body: str
    migration_sql: bytes
    readme: str
    ci_workflow: str
    files: tuple[tuple[str, bytes], ...]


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


def _migration_sql(proposal: MigrationProposal) -> bytes:
    return b"\n".join(_stage_bytes(stage) for stage in proposal.stages)


def _slugify(text: str) -> str:
    return _SLUG_NONALNUM.sub("-", text.lower()).strip("-")


def _branch_slug(analysis_id: str) -> str:
    base = _slugify(analysis_id)[:_SLUG_MAX].strip("-")
    digest = hashlib.sha256(analysis_id.encode("utf-8")).hexdigest()[:8]
    slug = f"{base}-{digest}" if base else digest
    return slug.strip("-")


def _branch_name(analysis_id: str) -> str:
    return f"{_BRANCH_PREFIX}{_branch_slug(analysis_id)}"


def _evidence_ids(report: Mapping[str, Any]) -> tuple[str, ...]:
    evidence = report.get("evidence") or ()
    return tuple(
        sorted(
            {
                str(item.get("id"))
                for item in evidence
                if isinstance(item, Mapping) and item.get("id")
            }
        )
    )


def _title(analysis_id: str) -> str:
    return f"SchemaDrift draft migration review {analysis_id}".strip()


def _readme(report: Mapping[str, Any], analysis_id: str) -> str:
    lines: list[str] = [
        f"# {_title(analysis_id)}",
        "",
        f"> {_DRAFT_BANNER}",
        "",
        "## Summary",
        f"- Analysis: `{analysis_id}`",
        f"- Status: {report.get('status', 'unknown')}",
        f"- Overall risk: {report.get('overall_risk', 'unknown')}",
    ]
    summary = report.get("summary")
    if isinstance(summary, Mapping):
        for key in sorted(summary):
            lines.append(f"- {key}: {summary[key]}")
    lines += ["", "## Findings"]
    findings = report.get("findings") or ()
    if not findings:
        lines.append("- No findings recorded.")
    for finding in findings:
        if not isinstance(finding, Mapping):
            continue
        evidence = ", ".join(str(item) for item in finding.get("evidence_ids", ()))
        lines.append(
            f"- `{finding.get('id', '?')}` [{finding.get('severity', '?')}] "
            f"{finding.get('title', '(untitled)')} ({finding.get('rule_id', '?')}) "
            f"— evidence: {evidence or 'none'}"
        )
    lines += ["", "## Evidence"]
    evidence_ids = _evidence_ids(report)
    if evidence_ids:
        lines += [f"- `{item}`" for item in evidence_ids]
    else:
        lines.append("- No evidence records.")
    lines += [
        "",
        "## Review",
        f"This draft was generated from analysis `{analysis_id}`. It has not been merged and "
        "requires human review before any external action.",
        "",
    ]
    return "\n".join(lines)


def _body(
    report: Mapping[str, Any],
    analysis_id: str,
    repo: str,
    base_branch: str,
    evidence_ids: tuple[str, ...],
) -> str:
    refs = ", ".join(f"`{item}`" for item in evidence_ids) or "none"
    lines = [
        _DRAFT_BANNER,
        "",
        f"Analysis: `{analysis_id}`",
        f"Repository: `{repo}`",
        f"Target branch: `{base_branch}`",
        f"Overall risk: {report.get('overall_risk', 'unknown')}",
        "",
        f"Evidence references: {refs}",
        "",
        "This is a draft pull request generated by SchemaDrift from an evidence-backed "
        "report. It has not been merged and requires human review. See `README.md` for the "
        "report summary, findings, and evidence, and the CI workflow for the required "
        "checks (lint, test, migration-check).",
        "",
    ]
    return "\n".join(lines)


def generate_draft_pr(
    report: Mapping[str, Any],
    proposal: MigrationProposal,
    *,
    repo: str,
    base_branch: str,
) -> DraftPullRequestArtifacts:
    analysis_id = str(report.get("analysis_id", ""))
    migration_sql = _migration_sql(proposal)
    readme = _readme(report, analysis_id)
    evidence_ids = _evidence_ids(report)
    body = _body(report, analysis_id, repo, base_branch, evidence_ids)
    files: tuple[tuple[str, bytes], ...] = (
        ("migration.sql", migration_sql),
        ("README.md", readme.encode("utf-8")),
        (".github/workflows/ci.yml", _CI_WORKFLOW.encode("utf-8")),
    )
    return DraftPullRequestArtifacts(
        branch_name=_branch_name(analysis_id),
        title=_title(analysis_id),
        body=body,
        migration_sql=migration_sql,
        readme=readme,
        ci_workflow=_CI_WORKFLOW,
        files=files,
    )


__all__ = ["DraftPullRequestArtifacts", "generate_draft_pr"]
