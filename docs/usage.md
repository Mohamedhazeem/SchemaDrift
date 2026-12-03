# SchemaDrift — Operator Usage Walkthrough

**Audience:** Backend engineers, DBAs, SREs, and platform engineers using SchemaDrift.
**Status:** Operator guide for the `001-schema-migration-guardian` feature.

SchemaDrift **recommends; it never deploys.** It analyzes a proposed PostgreSQL
migration, inspects a read-only target, correlates evidence, optionally validates a
candidate in a disposable sandbox, and produces a human-reviewable report and plan.
It never executes production DDL, never writes production data, and never changes
production state. The only external write in the first release is a human-approved
GitHub draft pull request.

## 0. Prerequisites

- An authenticated tenant membership with the `engineer` or `owner` role to submit
  analyses; the `approver` or `owner` role to decide Tier-2/Tier-3 approvals.
- A tenant-owned, read-only database connection profile bound to an allowlisted target.
- A pinned repository snapshot (immutable commit) for source-reference evidence.
- Local setup follows `docs/SETUP.md`; deployment follows `docs/deploy.md`.

## 1. Submit a migration

1. Open the SchemaDrift web UI and select a project.
2. Upload one migration file (default size limit 1 MiB). The file is content-hashed;
   the submitted filename is never used as a filesystem path.
3. Bind the analysis to a read-only database profile and a repository snapshot.
4. Start the analysis. An immutable `AnalysisRun` is created capturing tenant, actor,
   file hash, profile revision, source commit, target version, and UTC time.

The agent parses the SQL with a version-aware parser. Unsupported or ambiguous syntax
returns an explicit `PARSER_UNSUPPORTED` / `ANALYSIS_INCOMPLETE` result and is never
treated as safe.

## 2. Read the risk report

The report is a versioned object plus rendering. It contains:

- **Summary and overall risk** with a fixed severity set (critical, high, medium, low, info).
- **Findings**, each with a stable rule ID, severity, categorical confidence, status
  (`confirmed`, `likely`, `unknown`, `not_applicable`), affected objects, source span,
  evidence references, recommendation, and an explicit reversibility classification.
- **Evidence** records labelled by source (catalog, query statistics, repository,
  runbook) with collection time and coverage. Missing evidence is `UNKNOWN`, never `SAFE`.
- **Coverage and limitations**, including telemetry observation windows and any redaction
  that prevented matching.
- **Snapshot identifiers**: database profile revision, repository commit, parser/rule/
  model configuration versions.

If evidence conflicts, the report shows the conflict; it never silently upgrades an
`unknown` to `safe`.

## 3. Validate in a sandbox (Tier-2)

Sandbox validation is optional and requires explicit user approval.

1. Request validation of the candidate plan.
2. Review the Tier-2 approval prompt. It shows the image/version, data source, resource
   and time caps (default 2 CPU, 4 GB memory, 10 minute wall-clock limit), and expected cost.
3. Approve. A disposable, isolated sandbox is created with synthetic or sanitized data,
   a read-only root, capped tmpfs, and no production or cloud-metadata route.
4. Only plain `EXPLAIN (FORMAT JSON)` output is used. `EXPLAIN ANALYZE` is forbidden.
   Privileged, external, procedural, or unsafe operations are rejected and the sandbox
   is destroyed.
5. Results disclose environment mismatch and are marked indicative, not proof of
   production performance. The sandbox is destroyed automatically and the lifecycle is audited.

## 4. Propose a draft pull request (Tier-3)

The only first-release external write is creating a GitHub draft PR, and only behind a
Tier-3 approval gate.

1. The workflow persists the exact canonical action payload and calls `interrupt()`
   before any external call.
2. An authorized approver (not the requester) reviews the exact diff, branch, repository,
   and payload, and completes a step-up authentication.
3. On approval, the action is re-authorized (actor, tenant, installation, repository
   permission, target branch, action hash) and created idempotently; the returned URL/ID
   is recorded.
4. If the report, branch, repository, diff, or payload changes after approval, the
   approval is invalidated and a new approval is required. Rejection or expiry produces
   no external write and is audited.

## 5. Approvals, expiry, and retention

- Tier-2 and Tier-3 approvals expire after 24 hours and must be re-requested.
- Approvers are notified of a pending approval via in-app notification, email, and webhook.
- Completed analyses, evidence, and audit records are retained for **90 days** by default,
  then purged by a controlled, audited purge job. A shorter retention period may be
  applied only through an operator-mediated, audited configuration change and never
  extends beyond the platform default.

## 6. What SchemaDrift will not do

- It will not run production DDL, write production data, or change roles/permissions.
- It will not expose an arbitrary SQL, shell, or code-execution endpoint.
- It will not treat missing telemetry or references as proof that an object is unused.
- It will not fabricate rollback SQL; recovery may require backup/restore or a forward fix.

See `docs/security.md` for the threat model and `docs/architecture.md` for component
boundaries.