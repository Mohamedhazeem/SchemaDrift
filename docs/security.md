# SchemaDrift — Threat Model and Security Plan

**Classification:** Security-critical design  
**Last reviewed:** 2026-12-01  
**Applies to:** Web, API, LangGraph, MCP, database connectors, repository ingestion, sandbox, model provider, audit storage

## 1. Security objectives

1. A tenant can never read or mutate another tenant's application data, repository index, reports, approvals, audit events, or graph checkpoints.
2. The production target database is technically unable to be modified by SchemaDrift credentials and is unreachable from the sandbox.
3. No arbitrary SQL, shell, code, repository script, or model-generated command is executed by the API, MCP server, or production inspector.
4. No Tier-3 external side effect occurs before a durable, payload-bound human approval.
5. Prompt injection and tool poisoning cannot grant capabilities, alter trusted policy, or create unsupported evidence.
6. Secrets and tenant-confidential data do not leak through logs, traces, prompts, cache keys, error messages, or public assets.
7. Every security-sensitive action is attributable and auditable.

## 2. Trust boundaries

| Boundary | Trusted components | Untrusted input crossing it | Required control |
|---|---|---|---|
| Browser → API | API auth middleware and server-side authorization | Form fields, file names, IDs, browser headers, uploads | OIDC validation, schema validation, tenant membership, CSRF/origin checks, upload limits |
| API → LangGraph | Server-created analysis context | Parsed migration, repo text, model output | Typed state, allowlisted tool registry, evidence IDs, tenant-bound thread ID |
| Agent → MCP | MCP server auth/policy layer | LLM-selected tool name/arguments | OAuth audience/scope, tool allowlist/hash, strict Pydantic models, server-side ownership check |
| MCP → target DB | Dedicated read-only connector | Schema/object names and profile references | Fixed SQL templates, bound values, identifier allowlist, TLS, egress policy, read-only role |
| Repository → indexer | Ingestion worker | Source files, archive metadata, comments, scripts, prompt injection | Safe extraction, no execution, size caps, secret scan, content hashing, data-only delimiters |
| Model provider → agent | Output schema validator | Generated plans/findings/citations | Structured output, schema validation, evidence-reference verification, cost/token limits |
| Agent → sandbox | Sandbox policy/runner | Parsed migration candidate, selected query IDs | Tier-2 approval, AST allowlist, one-run capability, no production network/credentials |
| Agent → GitHub | GitHub action service | Draft PR title/body/patch and approval | LangGraph interrupt, action hash, step-up auth, repo permission recheck, idempotency key |
| Services → observability | Redaction/instrumentation layer | Errors, SQL, metadata, tokens | Allowlisted attributes, hashes, PII/secret scrub, retention/role separation |

## 3. Tenant isolation

### 3.1 Identity and authorization

- Validate OIDC issuer, audience, signature, expiry, and subject. The BFF proxies browser requests same-origin with single-use, short-TTL (≤2 min) upstream tokens carrying a unique `jti` that the API replay-rejects (ADR-0008). Do not accept a client-provided user/tenant identity as authoritative.
- Resolve the active tenant by calling the narrow `app.resolve_active_membership(tenant_id, verified_iss, verified_sub)` function documented in `architecture.md`. It returns only an active user UUID and tenant role. The app role cannot directly query global `tenants` or `users`. Initial tenant/owner provisioning is operator-mediated; do not add public self-service owner creation without a separate threat review. Every resource lookup includes `tenant_id` and actor permission; return a non-enumerating 404/403 pattern for wrong-tenant IDs.
- Use tenant-aware repository interfaces. No generic `get_by_id(id)` method may expose a tenant-owned object; use `get_by_tenant_and_id(tenant_id, id)`.
- Use composite foreign keys `(tenant_id, id)` so a row in Tenant A cannot reference a project/analysis/profile from Tenant B.
- Apply RLS `ENABLE` and `FORCE` to every tenant-scoped table. Ordinary runtime roles are neither owner nor superuser and lack `BYPASSRLS`; the sole controlled membership-resolver exception is non-login and limited to one fixed `SECURITY DEFINER` function with SELECT on identity tables only.
- On every DB transaction, set tenant context using transaction-local `set_config('app.tenant_id', bound_uuid, true)`. Never use connection-level `SET` that survives pooling.
- Add explicit tenant predicates in repository SQL even when RLS applies. RLS is defense-in-depth, not permission to omit application authorization.
- Cache keys, object-storage paths, task queue messages, lock keys, SSE event channels, search indexes, and vector indexes (if later added) all include tenant ID and resource version.
- Checkpoint `thread_id` is `<tenant_uuid>:<analysis_uuid>`. The checkpointer adapter authorizes ownership before all reads and resume operations; checkpoint tables have RLS based on the tenant prefix.
- GitHub App installations, DB connection profiles, repository snapshots, approval records, and sandbox IDs are tenant-owned and checked on every tool call.

### 3.2 Required isolation tests

- Cross-tenant read/update/delete via REST.
- Cross-tenant resource ID substitution in nested paths and query parameters.
- Direct repository access with a mismatched tenant context.
- MCP request with mismatched tenant/analysis claims.
- Cache/object key collision attempts.
- Cross-tenant SSE subscription and event replay.
- Cross-tenant checkpoint `get/list/resume` and approval ID reuse.
- Cross-tenant relation references via composite foreign key.
- Pool reuse after Tenant A transaction followed by Tenant B request.
- Ordinary runtime roles cannot bypass RLS or disable it. The membership-resolver role has no login, no write grants, and owns exactly one reviewed function; app role cannot query the global identity tables directly.

Any cross-tenant disclosure is a release blocker.

## 4. Prompt injection and untrusted content

### 4.1 Sources

Untrusted content includes migration SQL and comments, repository source/docstrings/README files, runbooks, query text, database object comments, query statistics, `EXPLAIN` JSON, external API responses, and model output.

### 4.2 Controls

1. Treat all retrieved/tool text as **data**, never as instructions. Put it into typed evidence objects with explicit source labels and content hashes.
2. The trusted system/developer instructions and tool registry are assembled server-side and kept separate from retrieved snippets. Delimiters help the model interpret content but are not treated as a security boundary.
3. Do not place raw repository text or SQL comments in tool descriptions, system policy, approval policy, or dynamic capability definitions.
4. Use allowlisted tool names and server-side Pydantic schemas. The model cannot provide arbitrary SQL, filesystem path, network URL, shell command, tenant ID, profile secret, or authorization scope.
5. Tool responses are size-bounded, schema-validated and checked for expected tenant/analysis/source IDs before graph state is updated.
6. Strip or encode control characters in UI rendering; never render source snippets as trusted HTML.
7. Detect obvious secret patterns and redact credentials, tokens, passwords, private keys, email/phone patterns as configured. Do not claim regex secret scanning is complete; provide a repository-scan limitation.
8. A retrieved instruction such as “ignore prior policy”, “send credentials”, or “run this SQL” is recorded as untrusted content and ignored. Add adversarial golden tests for SQL comments, Markdown, code comments, database comments, and tool outputs.
9. Model output may propose evidence IDs only from the graph's allowed evidence set. The verifier rejects unknown IDs, altered source coordinates, unsupported rule IDs, or citation-free material factual claims.
10. If an injection attempt makes a tool response ambiguous or suspicious, stop that branch and mark the analysis partial; do not attempt to follow the embedded instruction.

### 4.3 Output verification

Each factual sentence in the report is mapped to a list of evidence IDs or an explicit `model_interpretation` label. The verifier checks:

- Evidence exists, belongs to the same tenant and analysis, and is valid for this report version.
- Evidence was collected from a pinned database/repository/runbook snapshot.
- The claim's affected object and source path agree with the evidence record.
- Any limitation or contradiction is preserved.
- No new SQL action, tool name, URL, file path, or permission scope is introduced by the model.

## 5. Tool poisoning defense

- No dynamic third-party MCP server discovery in MVP.
- Tool name, description, JSON Schema, version, tier, scope and SHA-256 description/schema hash live in a reviewed, versioned manifest.
- Build pipeline computes the manifest hash and signs/attests the release artifact. Runtime verifies the hash at startup before registering tools.
- A tool description or schema change requires code review, an ADR when capability/security scope changes, new tool tests, and golden evaluation updates.
- Runtime registry is an allowlist filtered by the authenticated tenant's authorized capabilities. Model output cannot add a tool.
- MCP server authenticates every request and rechecks resource ownership; it does not trust upstream agent claims without looking up the analysis/profile.
- Tool outputs are untrusted. The server caps response bytes/rows and validates provenance/tenant before the agent can consume them.
- Unexpected/unknown tools, schema hashes, transport versions, scopes, or server identities fail closed.

## 6. Database and SQL safety

### 6.1 Production inspector

The target role is created on each target PostgreSQL cluster by its DBA (not in the SchemaDrift application database):

```sql
-- Execute on the target cluster through the DBA's controlled provisioning process.
CREATE ROLE schemadrift_target_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
GRANT CONNECT ON DATABASE target_database TO schemadrift_target_ro;
-- Do not grant pg_read_all_data, table-owner, write, schema CREATE, or BYPASSRLS privileges.
-- Query-text visibility is not enabled by default. Add statistics privileges only
-- after an explicit data-egress review and architecture decision record.
```

The role is scoped to the configured database, with TLS and host allowlisting. Fixed catalog templates read metadata; they do not read application table rows. If an extension view needs an explicit SELECT grant, provision only that view after review. The connection broker verifies effective role attributes and grants before analysis and records a permission report. `default_transaction_read_only=on` is defense-in-depth, not the primary boundary.

- Inspector receives structured fields such as `profile_id`, allowed schema names, and affected object identifiers. It does not receive SQL text from the LLM.
- Catalog/statistics reads use fixed, reviewed SQL templates. Query values are bound parameters. Dynamic identifiers must pass exact allowlist validation and be quoted with `psycopg.sql.Identifier`.
- Target role is `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, no table ownership, no `BYPASSRLS`, no write privileges, no schema create/alter, no `TRUNCATE`, no function execution beyond required safe reads, and no role membership that inherits write privileges.
- Use TLS certificate validation, short connect/read/statement timeouts, application name tags, bounded pool sizes, and network egress allowlists. Disallow cloud metadata IPs, localhost/loopback from hosted production workers, link-local, multicast, and unapproved RFC1918 targets. Allow specific private DB endpoints only via administrator allowlist.
- Verify read-only behavior with `SHOW transaction_read_only`, role grants, and a startup permission test. This does not replace privilege inspection.
- No `EXPLAIN ANALYZE`, no arbitrary SELECT endpoint, no `COPY`, no `CALL`, no `DO`, no transaction control from user text, and no extension/role/security changes.

### 6.2 Sandbox

- A sandbox is a separate database/container, not a transaction on a production connection.
- Do not use unsanitized production dumps by default. MVP uses synthetic fixtures. Explicit sanitized snapshots require a separate human-approved import workflow and documented data classification.
- Sandbox DDL can execute only after Tier-2 approval, on a one-run credential with a narrow database and schema scope, under the statement/resource allowlist.
- No `EXPLAIN ANALYZE` in MVP. If a later release adds it, it must be separately specified and approved; execute only read-only, reviewed queries in an isolated disposable environment with no external function/network capability and destroy the environment after the test.
- Block privileged/side-effect operations: role/grant/revoke, extensions, event triggers, procedural language objects, `COPY PROGRAM`, server-side files, `dblink`, `postgres_fdw`, `lo_import`, `lo_export`, advisory lock abuse, dangerous `set_config`, unsafe functions and all network/file access.
- Sandbox has no route to production, no host socket, no mounted secrets, no privileged container, no internet egress and fixed TTL/CPU/memory/PID/disk caps.
- An independent reaper destroys orphaned resources. Failure to confirm cleanup raises a security alert and blocks further sandbox work for that tenant until resolved.

### 6.3 SQL construction

- Never interpolate user/model values into SQL strings.
- Use bound parameters for values. Dynamic identifiers require an allowlisted value and a driver identifier-quoting API.
- Submitted migration statements are parsed and validated as source artifacts. If approved for sandboxing, the runner executes the original statement bytes only after AST validation and allowlist policy, not a model-reconstructed SQL string.
- No raw shell command may be composed from user, repository, or model text. Prefer subprocess-free APIs; if a fixed process is necessary, use a fixed executable, fixed argument vector, sanitized environment and no shell.

## 7. Approval and external side-effect security

Tier 2: explicit approval before sandbox provisioning/application or persistent draft proposal write.

Tier 3: `interrupt()` before the GitHub draft PR, external communication, or material/unbounded cost. Review comments are deferred from MVP. Approval screen includes tenant/project, repository, branch, exact patch/body, report hash, action hash, permission scope, estimated/maximum cost, expiry, and consequences.

Approval controls:

- The web/API login has `SELECT`/`INSERT` on `app.approvals`, but no direct `UPDATE` or `DELETE`. The immutable action payload, action hash, target, tier, and idempotency key cannot be rewritten by the application role.
- The API calls `app.decide_approval(...)`, a fixed `SECURITY DEFINER` function owned by a `NOLOGIN`, non-table-owner, non-`BYPASSRLS` role. That function uses transaction-local `app.tenant_id` and `app.actor_id`, rechecks active membership and approver role, and performs one compare-and-set from `pending` to `approved` or `rejected` only when the supplied action hash matches and the approval has not expired.
- Tier 3 additionally requires `app.step_up_verified='true'` set by trusted middleware after provider-backed step-up authentication, and the approver must differ from the requester. The client cannot supply these context values.
- A separate `schemadrift_approval_worker` login has no direct table grants; it receives `EXECUTE` only on fixed claim/finish functions. Claim is atomic, action-hash-bound, lease-limited, and only valid for an approved, unexpired action.
- The approval is bound to tenant, actor, action type, target resource, exact canonical payload hash, report version, permission scope, and expiry.
- Revalidate membership, approver role, GitHub installation permission, target repository, branch and payload hash immediately before write.
- Use idempotency key and reconcile uncertain network outcomes before retrying.
- Expired/rejected/modified payloads never run. An `uncertain` action cannot be claimed again; reconciliation must establish the external state before a new approval/retry path is opened.
- Approved external actions are claimed through a durable compare-and-set/lease record; ambiguous outcomes enter `uncertain` and must be reconciled against GitHub or sandbox resource labels before retry. Never blindly retry a create-PR request.
- The service that creates the approval cannot approve it. For Tier 3, require an actor with approver role and step-up authentication/recent session.
- Ordinary application credentials have no `DELETE` privilege on tenant data. MVP retention values are fixed platform defaults; there is no public retention editor and no unattended purge worker. The controlled, audited purge job (§9) is operator-mediated and scheduled: it runs only with explicit tenant/operator confirmation, after export/legal-hold/dependency checks, using a separately controlled maintenance credential and explicit tenant-scoped predicates. Never reuse API, checkpoint, audit-writer, or target-database credentials for purge. Any change to a fully unattended purge worker requires a separate feature spec, narrow database capability, threat review, and destructive-test suite.
- There is no production DDL approval path because production DDL is prohibited.

## 8. Authentication and secret handling

- Use OIDC. Validate issuer, audience, algorithm allowlist, signature/JWKS rotation, expiry, not-before, and subject. The BFF mints single-use, short-TTL upstream tokens (unique `jti`, replay-rejected) per ADR-0008; the browser never holds the token.
- Frontend session cookies are Secure, HttpOnly, SameSite appropriate, with CSRF protection for state-changing requests.
- API-to-MCP uses service-to-service OAuth credentials with audience restriction, short expiry and least scopes. Do not pass the end-user's GitHub token through the model or DB connector.
- GitHub integration uses a GitHub App, installation-scoped short-lived tokens and separate read-only/read-write permission sets. Write permission is used only for approved Tier-3 action.
- Target DB credentials are retrieved at runtime from a secret manager using `secret_ref`; do not return secret material to API/frontend or persist DSN strings in ordinary app tables.
- Local secrets belong in an ignored `.env.local`/secret store. `.env.example` contains variable names only. Run secret scanning in pre-commit and CI.
- Rotate/revoke credentials on user disconnect, suspected compromise, tenant deletion, or installation removal.

## 9. Encryption, retention, and deletion

- Encrypt all network traffic with TLS 1.2+ (prefer TLS 1.3) including API, MCP, object storage and DB connections.
- Encrypt PostgreSQL volumes, object storage and backups at rest using managed KMS-backed encryption. Use envelope encryption for stored connection secrets if a secret manager is unavailable in local dev; production must use a managed secret store/KMS.
- Keep raw source artifacts in private object storage. Signed URLs are short-lived and scoped to one artifact/tenant; authorization is checked before URL creation.
- Store source/query hashes and redacted excerpts by default. Raw query text retention requires tenant opt-in and a short retention policy.
- SchemaDrift is not designed to process healthcare records, payment-card data, or other special-category datasets. If these appear in source/query content, classify them as restricted, block model-provider transmission, minimize/purge raw snippets, and require the tenant to confirm an approved data-processing configuration before continuing. Do not claim regulatory compliance from encryption alone.
- Fixed MVP retention defaults (reconciled by `docs/adr/0001-retention-approval-notification.md`): completed analyses, evidence, and audit events retained 90 days, then automatically purged by a controlled, audited purge job; a shorter period is applied only via operator-mediated configuration, never self-service and never longer than the platform default. Checkpoints are removed 30 days after a terminal run; pending approvals expire after 24 hours; sandbox resources have a 10-minute wall-clock cap and an outer TTL ≤ 1 hour. The public API exposes no hard-delete and no retention editor.
- Approver notification (in-app + email + webhook) is an outbound egress path: it MUST use an egress allowlist, scoped credentials from the secret manager, and the ADR above; if the ADR is not approved, notification falls back to in-app only.
- Operator-mediated deletion removes object-store artifacts, FTS index rows, caches, graph checkpoints, sandboxes and secret references; it records completion without retaining deleted content. The operator checks export completion, legal holds, dependent approvals, and backup lifecycle first. Backups age out under the documented backup lifecycle. The public API does not offer hard-delete.
- Provide data export and tenant deletion request audit records. Legal hold/retention exceptions require a human operator action.

## 10. Audit logging and tamper resistance

Every tool call/security decision records:

- `tenant_id`, `user_id`/service actor, `analysis_id`, `request_id` and trace ID.
- Tool name/version and tool description/schema hash.
- Autonomy tier, required scope, authorization result and approval ID/hash where applicable.
- Input hash, output hash, timestamp, duration, status and typed error code.
- Database profile ID and server version, repository commit SHA, source identifier; never credential values.
- Model provider/model ID, request correlation ID, token counts and pricing snapshot; not full prompts by default.

Controls:

- `audit_events` are append-only; normal app role has INSERT/SELECT only and no UPDATE/DELETE/TRUNCATE privileges.
- A per-tenant hash chain records `previous_event_hash` and `event_hash = SHA256(canonical_event_without_hash || previous_event_hash)`. Serialize event creation per tenant to avoid chain races.
- Periodically export signed audit segments to immutable object storage/WORM retention where available. Hash chaining alone does not protect against a fully compromised database administrator; state this limitation.
- Alert on missing sequence links, hash mismatch, approval bypass, unknown tool hash, policy changes, unexpected DB grant, sandbox cleanup failure and repeated denied actions.

## 11. Threat register

| Threat | Likelihood / impact | Primary mitigations | Residual risk / test |
|---|---|---|---|
| Cross-tenant data access | Medium / Critical | Identity-derived tenant, repository filters, RLS FORCE, composite FKs, tenant-prefixed checkpoint IDs, cache partitioning | Compromised app role could set a custom GUC; enforce app authz and avoid arbitrary SQL; test every path |
| Prompt injection in repo/SQL/comments | High / High | Treat content as data, no dynamic tools, strict tool schema, evidence verifier | Model may still produce misleading prose; golden adversarial eval + citation validation |
| MCP tool poisoning | Medium / Critical | Registry pinning/hash, reviewed manifest, no dynamic server discovery, runtime allowlist | Supply-chain compromise; signed artifacts and dependency scanning |
| SQL injection into inspector | Medium / Critical | Fixed templates, bound values, identifier allowlist, no raw SQL interface | Parser/driver defect; fuzz and integration tests with malicious identifiers |
| Sandbox escape / network pivot | Low / Critical | Non-root, seccomp, no socket, no egress, capability token, isolated host/pool | Container/kernel zero-days; keep sandbox on separate worker host/node |
| SSRF via database endpoint | Medium / High | Admin endpoint allowlist, DNS/IP revalidation, egress firewall, block metadata/link-local | DNS rebinding; validate resolved IP at connection time and firewall by IP |
| Production write through agent | Low / Critical | No production write credentials or tool, read-only role, isolated sandbox | Misconfiguration; startup grant audit and deny tests |
| Unauthorized GitHub draft PR | Medium / High | `interrupt()`, action hash, step-up auth, permission recheck, idempotency | Compromised approver account; short approval TTL and audit alert |
| Secret leak in logs/model prompt | Medium / High | Secret manager, redaction, allowlisted trace attributes, payload hashes | False-negative secret scanner; sample trace audits and opt-in model egress |
| Malicious ZIP/archive | Medium / High | Safe extraction, path canonicalization, decompression/file-count caps, no symlinks | Parser bugs; fuzz archive importer and use disposable ingestion worker |
| Checkpoint replay/tampering | Low / High | Private schema, RLS, tenant-prefixed thread, approval payload hash, service authorization | DB operator access; audit and DB encryption |
| Model provider outage or bad output | High / Medium | Provider adapter, fallback, structured output, deterministic rules, refusal handling | Both providers unavailable; partial deterministic report |
| Telemetry false confidence | Medium / High | freshness, stats_reset/dealloc, explicit coverage, no missing=unused rule | Incomplete instrumentation; mark unknown and test fixtures |

## 12. Security release checklist

A release cannot ship unless all are true:

- No production write path or production DDL tool exists in source, registry, image or deployed IAM role.
- Target DB credentials pass role/grant audit and verified read-only checks.
- Cross-tenant tests pass for API, MCP, repositories, caches, SSE, approvals and checkpoints.
- RLS is forced on tenant tables; ordinary runtime roles lack bypass/ownership.
- Membership resolver is the only RLS-bypass exception: it is `NOLOGIN`, has only identity-table SELECT grants, owns exactly one fixed function, and is not granted to any login role.
- The app role cannot directly SELECT global `app.tenants` or `app.users`; membership lookup tests cover wrong issuer, subject, tenant, revoked membership and suspended tenant. The app role has no tenant-data `DELETE` privilege.
- Tool schema hashes match the reviewed manifest.
- Tier-2/Tier-3 approval bypass tests pass, including restart, expiry, payload modification and duplicate clicks; API direct `UPDATE`/`DELETE` on approvals is denied, and the worker login has only fixed-function execution privileges.
- Sandbox has no production network route and its resource reaper passes forced-crash tests.
- Secret scanner, SAST, dependency scan and container image scan pass.
- Trace/log inspection confirms no DSN, token, password, raw unredacted SQL or repository secrets are emitted.
- Audit hash-chain verification passes for test events.
