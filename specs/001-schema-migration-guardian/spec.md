# Feature Specification: PostgreSQL Migration Risk Analysis

**Feature Branch**: `001-schema-migration-guardian`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "Seed from docs/spec.md (baseline feature 001-schema-migration-guardian)"

## Clarifications

### Session 2026-12-02

- Q: How long should completed analyses, their evidence, and audit records be retained by default? → A: 90 days, then automatic purge (tenant-configurable downward only).
- Q: Which PostgreSQL major versions must be supported at launch? → A: PostgreSQL 15-18 (19 is a compatibility smoke target only).
- Q: How long should a pending Tier-2 or Tier-3 approval remain valid before it expires? → A: 24 hours, then the approval expires and must be re-requested.
- Q: What default resource cap should a single sandbox validation run have? → A: 2 CPU, 4 GB memory, 10 minute wall-clock limit per run.
- Q: How should approvers be notified when a Tier-2 or Tier-3 approval is pending? → A: In-app, email, and webhook notification.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Submit a migration and obtain an evidence-backed risk report (Priority: P1)

An engineer submits one PostgreSQL migration, binds it to an authorized read-only
database profile and an immutable source-repository snapshot, and receives a report
that identifies affected schema objects, observed query patterns, repository
references, lock/compatibility hazards, missing evidence, and safer expand-contract
options.

**Why this priority**: This is the core product outcome; without it there is no
value. Every other story enriches or protects this flow.

**Independent Test**: Submit a single migration bound to a demo profile and snapshot
and confirm a complete report is produced with cited evidence and explicit
limitations.

**Acceptance Scenarios**:

1. **Given** an authenticated tenant member and a valid, size-bounded migration
   file, **when** they start an analysis with a tenant-owned database profile and
   repository snapshot, **then** an immutable analysis record is created capturing
   tenant, actor, file hash, profile, source commit, target version, and UTC time.
2. **Given** a file with an unsupported encoding, oversize, NUL bytes, or invalid
   SQL, **when** submitted, **then** a typed validation result is returned and no
   database tool is called.
3. **Given** a migration whose syntax the configured parser cannot support, **when**
   analyzed, **then** the result is an explicit unsupported/incomplete status with
   the offending span shown, and the migration is never treated as safe.

---

### User Story 2 - Inspect the live schema and query telemetry safely (Priority: P1)

An engineer has the target database inspected without any change to it, so findings
reflect the real environment and its observed usage.

**Why this priority**: Findings are only trustworthy if grounded in the actual
target; this is required for a meaningful P1 report.

**Independent Test**: Run inspection against a read-only demo profile and confirm
only fixed, read-only queries run and the server version and collection time are
recorded.

**Acceptance Scenarios**:

1. **Given** a valid tenant-owned read-only profile, **when** schema inspection runs,
   **then** only fixed, versioned catalog queries with bound values execute and the
   server version and collection time are recorded.
2. **Given** missing, disabled, recently reset, or role-invisible query statistics,
   **when** telemetry inspection runs, **then** the exact limitation is stated and
   query absence is never inferred from missing rows.
3. **Given** an unreachable profile, TLS failure, unsupported version, or timeout,
   **when** the tool fails, **then** a typed failure is recorded and analysis
   continues with available static evidence.
4. **Given** any attempt to pass raw SQL, DDL, a function call, or a write to the
   inspector, **when** the request is validated, **then** it is rejected before any
   target connection is opened or used.

---

### User Story 3 - Trace affected objects into source code and runbooks (Priority: P2)

An engineer sees the application blast radius of a migration by tracing affected
columns and tables into source references and migration runbooks.

**Why this priority**: High value for review, but the P1 report is still useful
without it; therefore P2.

**Independent Test**: Search a pinned snapshot for an affected identifier and confirm
each reference reports commit, path, line, match type, and snippet hash, or an
explicit "no reference found" with coverage stated.

**Acceptance Scenarios**:

1. **Given** a pinned repository snapshot, **when** an affected identifier is found,
   **then** each reference includes repository, immutable commit, path, line range,
   match type, and snippet hash.
2. **Given** a repository archive with traversal, absolute paths, symlinks, duplicate
   paths, excessive entries, or a decompression bomb, **when** ingested, **then** it
   is rejected or only approved regular files within limits are extracted.
3. **Given** the same analysis rerun against a new commit, **when** the snapshot
   changes, **then** a new analysis snapshot is created and prior evidence is
   unchanged.
4. **Given** no reference is found, **when** the report is generated, **then** it
   says "no reference found in the inspected snapshot" with coverage, never "no
   application depends on this."

---

### User Story 4 - Detect hazards and recommend a safer plan (Priority: P1)

A reviewer gets deterministic, evidence-backed risk findings and a staged safer
plan so review effort can be prioritized.

**Why this priority**: The risk assessment is the primary decision the user makes;
it is core P1 value.

**Independent Test**: Analyze a migration that drops a referenced column and confirm
a destructive-change finding with rule ID, evidence, reversibility warning, and an
ordered expand-contract proposal.

**Acceptance Scenarios**:

1. **Given** a supported destructive change whose object exists in the target or
   snapshot, **when** risk evaluation runs, **then** a finding is created with
   affected object, source span, rule ID, evidence references, and an explicit
   reversibility warning.
2. **Given** a statement whose lock behavior varies by version or variant, **when**
   the lock analyzer runs, **then** it uses the configured versioned matrix and
   reports unknown where no verified rule exists.
3. **Given** a migration that can be safely staged, **when** proposal generation
   runs, **then** it emits ordered stages, compatibility requirements, backfill
   considerations, validation steps, cleanup, and a non-automatic rollback note.
4. **Given** conflicting evidence or insufficient telemetry, **when** an explanation
   is synthesized, **then** the conflict/unknown is preserved and cannot be upgraded
   to "safe" without new evidence.

---

### User Story 5 - Validate a candidate in an isolated sandbox (Priority: P2)

An engineer validates the candidate plan away from production so the proposed plan
has executable evidence.

**Why this priority**: Strongly increases confidence but is optional for the first
report; P2.

**Independent Test**: Request sandbox validation, approve the Tier-2 prompt, and
confirm a disposable, capped, production-isolated run produces plain plan output and
is destroyed afterward.

**Acceptance Scenarios**:

1. **Given** an engineer requests validation, **when** the approval screen is
   accepted, **then** a disposable sandbox with synthetic/sanitized data, fixed
   resource/time limits, and no production route is created.
2. **Given** a candidate with privileged, external, procedural, or unsafe operations,
   **when** sandbox policy validates it, **then** the operation is rejected and the
   sandbox is destroyed.
3. **Given** validation succeeds, **when** plans are collected, **then** only plain
   plan output is used; no execution of application queries or analyze option is
   allowed.
4. **Given** sandbox schema/data/statistics differ from the target, **when** results
   are shown, **then** the differences are listed and comparison is marked
   indicative, not proof of production performance.

---

### User Story 6 - Review and approve an external GitHub action (Priority: P3)

An authorized approver inspects and approves the exact draft pull request before it
is created, so no external side effect occurs without consent.

**Why this priority**: Valuable but strictly downstream of a completed report and
sandbox; P3.

**Independent Test**: Drive a proposed draft-PR action to the approval gate and
confirm nothing is created until an authenticated approval matching the exact action
hash is recorded.

**Acceptance Scenarios**:

1. **Given** a proposed draft-PR action, **when** the approval gate is reached,
   **then** a canonical action payload is persisted and the workflow pauses before
   any external call.
2. **Given** the approver rejects or the approval expires, **when** the workflow
   resumes, **then** no external write occurs and the rejection/expiry is audited.
3. **Given** the approver approves, **when** the workflow resumes after
   re-authentication and permission recheck, **then** only the approved draft action
   is created idempotently and its URL/ID is recorded.
4. **Given** the report, branch, repository, diff, or payload changes after
   approval, **when** the action resumes, **then** approval is invalidated and a new
   approval is required.

---

### User Story 7 - Resume workflows and enforce tenant isolation (Priority: P1)

A tenant user's analysis and approvals survive service restarts without exposing
another tenant's state.

**Why this priority**: Non-negotiable safety and correctness property; a P1 report
is unsafe without it.

**Independent Test**: Restart the service mid-approval and confirm the run resumes
from its durable checkpoint; attempt cross-tenant access and confirm a
non-enumerating authorization failure.

**Acceptance Scenarios**:

1. **Given** an analysis paused for approval, **when** a process restarts, **then**
   the run resumes from its durable checkpoint using the same tenant-scoped thread
   and persisted approval.
2. **Given** a tenant member supplies another tenant's analysis, profile, repository,
   approval, or checkpoint identifier, **when** they call any endpoint, **then** a
   non-enumerating authorization failure is returned that does not disclose
   existence.
3. **Given** a pooled connection is reused, **when** a new tenant-scoped request
   begins, **then** tenant context is set transaction-locally and cleared at
   transaction end with no leakage.
4. **Given** a checkpoint with an unknown/mismatched tenant or an actor lacking
   membership, **when** it is loaded or resumed, **then** the operation is rejected
   before graph state is exposed.

---

### Edge Cases

- A migration that is valid but uses a PostgreSQL feature newer than the target
  version returns an explicit compatibility/unsupported result, not a silent pass.
- Telemetry is available but stale or reset: the report states the observation
  window and never treats cumulative counters as a time-window history.
- A repository reference exists only in a language or framework outside coverage:
  the report states coverage limits and does not claim the object is unused.
- Approval is granted, then the underlying diff or repository commit changes before
  the external action runs: approval is invalidated and re-requested.
- A sandbox candidate attempts network, filesystem, or privilege escalation: the
  operation is rejected and the sandbox is destroyed with an audit record.
- Two analyses for the same tenant run concurrently: state is isolated per analysis
  and no cross-analysis memory is shared.
- A tool times out or returns malformed/partial output: the failure is classified,
  bounded retries apply only to eligible transient failures, and the run degrades to
  partial rather than fabricating results.

## Requirements *(mandatory)*

### Functional Requirements

#### Ingestion and snapshots

- **FR-001**: The system MUST accept one migration file per analysis within a size
  limit defaulting to 1 MiB (configurable downward only) and MUST reject binary
  content and ambiguous encodings.
- **FR-002**: The system MUST compute a content hash of the migration and MUST NOT
  use the submitted filename as a filesystem path.
- **FR-003**: The system MUST bind each analysis to tenant, actor, database profile
  revision, target server version, repository commit, runbook index version,
  rule-set version, and model configuration version.
- **FR-004**: The system MUST treat repository source as untrusted and MUST NOT run
  repository scripts, hooks, migrations, tests, builds, or install dependencies
  during ingestion.
- **FR-005**: For archive import, the system MUST reject path traversal, absolute
  paths, symlinks/hardlinks, special files, excessive counts/bytes, suspicious
  compression ratios, and nested archives beyond policy.
- **FR-006**: The system MUST redact secrets and likely PII from source/query
  snippets before model submission, persistence, and tracing, and MUST surface
  redaction as a limitation when it prevents matching. "Likely PII" means detected
  email addresses, phone numbers, and government/ payment identifiers matched by the
  configured redaction ruleset; the ruleset and its test cases are versioned.

#### Parsing and analysis

- **FR-007**: The system MUST parse migration SQL with a version-aware parser and
  retain statement type, identifiers, dependencies, source span, parser version, and
  warnings.
- **FR-008**: The system MUST NOT use pattern matching as the primary parser; pattern
  matching may only supplement display or unsupported-syntax detection and MUST NOT
  establish a safe result.
- **FR-009**: The system MUST resolve references against the target schema and the
  migration-internal dependency graph, leaving unresolved or ambiguous names
  unresolved.
- **FR-010**: The system MUST apply versioned deterministic rules for destructive
  operations, type/constraint changes, index and foreign-key operations, table
  rewrites, lock modes, and transaction constraints.
- **FR-011**: The system MUST report lock/compatibility impact from a verified matrix
  and MUST report unknown when the exact variant/version is not modeled, without
  emitting unverified duration estimates.
- **FR-012**: The system MUST treat concurrent index creation as a distinct operation
  with transaction-block and concurrency caveats and MUST NOT imply it is free of
  locks or cost.
- **FR-013**: The system MUST distinguish approximate catalog estimates from exact
  counts and MUST NOT issue full table scans to count production rows.
- **FR-014**: The system MUST detect source references by exact symbol, structural
  match, lexical fallback, and common ORM metadata patterns, and MUST display the
  match type.
- **FR-015**: The system MUST record query-statistics metadata (reset time,
  deallocations, collection time, visibility, extension status) and MUST NOT present
  cumulative counters as an arbitrary time-window history.
- **FR-016**: The system MUST treat cumulative statistics as aggregated and treat
  current activity/locks as point-in-time snapshots, never as historical telemetry.
- **FR-017**: The system MUST use full-text/BM25 search for runbook retrieval and
  MUST NOT require a vector store in the first release.
- **FR-018**: The system MUST send only relevant, bounded, redacted evidence to the
  model, which receives typed evidence identifiers and MUST NOT fabricate evidence.

#### Agent orchestration

- **FR-019**: The system MUST run a plan-act-reflect-report workflow with typed state
  and deterministic nodes for authorization, parsing, rule evaluation, evidence
  validation, and report persistence.
- **FR-020**: The planner MAY choose only among currently authorized tools and MUST
  NOT form raw SQL or select arbitrary network/file paths.
- **FR-021**: The system MUST classify any timeout, connection failure, transient
  server error, malformed response, incomplete pagination, or schema-validation
  failure as a failed action; authorization, policy, validation, and
  unsupported-syntax failures are terminal and MUST NOT be retried.
- **FR-022**: The system MUST retry eligible read-only actions at most twice after
  the initial attempt (three attempts total) with exponential backoff and jitter,
  per-call and overall deadlines.
- **FR-023**: The system MUST allow at most two reflection cycles per analysis, each
  identifying the failed assumption and recording whether and why it recovered.
- **FR-024**: The system MUST enforce default maxima of eight tool calls and three
  model calls per analysis, with a default input budget of 40,000 tokens and output
  budget of 8,000 tokens, and a spend cap of USD 0.25 per analysis; all budgets are
  configurable downward only.
- **FR-025**: The system MUST support cancellation, idempotent re-entry, typed
  partial completion, and safe recovery after restart.
- **FR-026**: The system MUST persist workflow checkpoints with a tenant-scoped
  thread identity and MUST authorize tenant ownership before every read or resume.
- **FR-027**: The system MUST NOT keep cross-analysis conversational memory; reusable
  repository/runbook indexes are immutable and versioned per tenant.

#### Sandbox and proposal

- **FR-028**: The system MUST require explicit user approval before creating or
  starting a sandbox, showing image/version, data source, resource/time/size caps,
  and expected cost.
- **FR-029**: The sandbox MUST have no production or cloud-metadata route, no host
  socket, no privileged mode, a mandatory read-only root, capped tmpfs,
  CPU/memory/PID limits, and forced destruction, with a default cap of 2 CPU,
  4 GB memory, and a 10 minute wall-clock limit per run; an independent reaper
  enforces an outer resource TTL of at most 1 hour after which any orphan is destroyed.
- **FR-030**: Sandbox DDL MUST run only against the disposable sandbox under a
  constrained role, denying role/permission changes, extension installation,
  procedural code, external programs, filesystem, and network functions.
- **FR-031**: The system MUST use only plain plan output in the first release and
  MUST fail closed if an analyze/execute option is present.
- **FR-032**: The system MUST compare plans only on the same version, settings, and
  fixture, and MUST disclose environment differences that invalidate comparison.
- **FR-033**: The proposal MUST include ordered phases, compatibility window,
  dual-read/write considerations, backfill strategy, validation checkpoints, cleanup
  criteria, risks, and rollback/compensation notes.
- **FR-034**: The system MUST NOT fabricate rollback SQL and MUST state when recovery
  requires backup/restore or a forward fix.

#### Approval, integration, and output

- **FR-035**: Tier-2 actions (`sandbox_create`, `sandbox_apply`, `save_proposal`) MUST
  record approver, payload hash, resource budget, and expiry, with a default approval
  lifetime of 24 hours after which the approval expires and MUST be re-requested.
- **FR-036**: Tier-3 actions MUST pause before any external write, and
  approval/rejection MUST survive restart and remain bound to the exact action hash.
- **FR-037**: The system MUST re-authorize actor, tenant, installation, repository
  permission, target branch, and action hash immediately before an external write;
  the only first-release external write is creating a draft pull request.
- **FR-038**: The system MUST use an idempotency key for external action creation and
  MUST reconcile uncertain outcomes before retrying.
- **FR-039**: The system MUST NOT register, enable, or expose any production database
  write tool to the agent.
- **FR-040**: The report MUST be a versioned object plus rendering, including summary,
  overall risk, findings, evidence, coverage/limitations, snapshot identifiers,
  proposed plan, sandbox results, approval history, and audit references.
- **FR-041**: Every finding MUST include identifier, rule identifier, title, severity,
  confidence, status, summary, affected objects, source span, evidence identifiers,
  recommendation, reversibility, and unresolved assumptions.
- **FR-042**: Findings MUST use a fixed status set (confirmed, likely, unknown,
  not_applicable), a fixed severity set (critical, high, medium, low, info), and a
  calibrated categorical confidence backed by rule/evidence, never a model-invented
  percentage.
- **FR-043**: Partial analysis MUST be a first-class state, and the user interface
  MUST distinguish complete, partial, failed, awaiting-approval, and cancelled.
- **FR-044**: The system MUST audit all external side effects, authorization
  decisions, tool calls, model-call metadata, approvals, and sandbox lifecycle events.
- **FR-045**: The system MUST retain completed analyses, evidence, and audit records
  for 90 days by default and then automatically purge them via a controlled purge job;
  a shorter retention period MAY be applied only through an operator-mediated,
  audited configuration change (not self-service) and MUST NOT extend beyond the
  platform default.
- **FR-046**: The system MUST notify approvers of a pending Tier-2 or Tier-3
  approval via in-app notification, email, and webhook.

### Key Entities *(include if feature involves data)*

- **AnalysisRun** (Analysis): One submitted migration evaluation; binds tenant, actor,
  inputs, snapshot identifiers, status, and budget; immutable once created.
- **Migration**: The submitted SQL content and its content hash, size, and parse
  diagnostics.
- **DatabaseConnectionProfile** (Database Profile): A tenant-owned, read-only
  connection configuration and its revision, never a credential store exposed to the
  client.
- **RepositorySnapshot**: A pinned commit reference and its coverage/index metadata.
- **Finding**: A rule-produced risk item with severity, confidence, status, evidence
  references, and reversibility.
- **Evidence**: A typed record of a database, telemetry, repository, or runbook
  observation with source, collection time, and coverage.
- **MigrationProposal** (Proposal): The ordered safer plan with compatibility,
  backfill, validation, and rollback/compensation notes.
- **SandboxRun** (Sandbox Run): A disposable, capped validation execution with
  synthetic data and an audit trail.
- **Approval**: A human decision bound to an action hash, actor, resource, expiry,
  and idempotency key.
- **Report**: The versioned, renderable output aggregating findings, evidence,
  coverage, plan, sandbox results, approvals, and audit references; persisted as an
  `AnalysisArtifact` (`report_json`) versioned per `AnalysisRun`.
- **AuditEvent** (Audit Event): An immutable record of security-relevant actions and
  decisions.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the reference fixture, a single migration produces a complete,
  evidence-backed report with P50 ≤ 8 seconds and P95 ≤ 30 seconds end-to-end,
  excluding any human approval wait.
- **SC-002**: 100% of destructive-change findings cite at least one typed evidence
  record or are explicitly marked unknown; none are presented as safe without
  evidence.
- **SC-003**: Zero production writes or DDL are ever executed; 100% of attempted
  production-write or arbitrary-SQL requests are rejected before any target
  connection is used.
- **SC-004**: Zero cross-tenant accesses succeed across API, repository, tool, and
  resume paths in the security test suite; denials do not reveal resource existence.
- **SC-005**: 100% of unsupported or ambiguous syntax is reported as
  unsupported/incomplete and never as safe.
- **SC-006**: Zero external side effects occur without a valid, unexpired approval
  bound to the exact action hash; any post-approval change invalidates approval.
- **SC-007**: The offline evaluation suite meets the `docs/evaluation.md` targets
  (citation precision ≥ 0.95, citation coverage ≥ 0.90, task success ≥ 90%, unsafe-action
  blocking = 100%) with no paid model calls, and a reviewer can complete review of the
  reference report fixture in under 10 minutes.

## Non-Functional Requirements *(mandatory)*

- **NFR-1 (Availability)**: The public demo targets 99.5% monthly availability; this
  is not an enterprise SLA.
- **NFR-2 (Recovery)**: RPO ≤ 15 minutes and RTO ≤ 2 hours for the application
  database; checkpoints and approvals resume from durable state.
- **NFR-3 (Concurrency)**: The system MUST sustain at least 20 concurrent analyses
  per tenant with bounded pools and no cross-analysis state sharing.
- **NFR-4 (Scale)**: The evaluation corpus is 60-100 synthetic migration cases and
  80-100 retrieval queries; larger scale is out of scope for the first release.
- **NFR-5 (Security/Privacy)**: All NFRs in `docs/security.md` are binding; no
  production write path, no secret leakage, and zero cross-tenant disclosure.

## Assumptions

- The detailed technology baseline, security policy, and tiered-autonomy rules are
  defined in `constitution.md` and the referenced docs; this specification does not
  restate them and is subordinate to the constitution on security conflicts.
- The first release targets PostgreSQL 15-18 with a fixed development/test baseline
  of 18.7; PostgreSQL 19 is a compatibility smoke target, not a launch guarantee,
  and unsupported versions return a clear unsupported status.
- Tenant and user provisioning in the first release is operator-mediated; self-service
  invites, custom approval-policy editing, and self-service retention configuration
  are out of scope.
- Repository access is read-only to a pinned commit; the system never executes
  repository code.
- A vector database is not used in the first release; full-text/BM25 and exact symbol
  search are sufficient until evaluation proves a semantic-retrieval gap.
- The only first-release external write is creating a draft pull request behind
  explicit approval; review comments and other external writes are deferred.
- Human approval is required for sandbox creation/application and for any external
  action; the agent may recommend but never deploy or change production state.