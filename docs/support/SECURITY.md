# Security Policy

**Project:** SchemaDrift
**Applies to:** This repository and its deployment artifacts.

## Reporting a vulnerability

Report suspected or confirmed security vulnerabilities **privately**. Do not open a
public issue, pull request, or discussion for an undisclosed vulnerability.

- Use the repository's private vulnerability reporting (GitHub Security Advisories →
  "Report a vulnerability") on the project's GitHub repository.
- If private reporting is unavailable, contact the maintainers through the private
  channel named in the project's `SECURITY.md` / maintainer contact. Do not post
  exploit details in public.
- Include: affected component and version/commit, a description of the issue, impact,
  and reproduction steps. Redact any real secrets, credentials, or tenant data.

Please do not include real production data, secrets, or personal data in a report.
Provide synthetic or sanitized reproduction material only.

## What is in scope

- Cross-tenant data access or disclosure across API, repository, MCP, cache, or checkpoint paths.
- Any path that could execute production DDL or write production data.
- Secret or PII leakage through logs, traces, prompts, or public assets.
- Approval bypass for Tier-2/Tier-3 actions.
- Unsafe SQL execution or sandbox escape.

## Response expectations

- We aim to acknowledge a private report within a few business days.
- We will coordinate a fix and disclosure timeline with the reporter.
- Please allow reasonable time to remediate before public disclosure.

## Security invariants (non-negotiable)

SchemaDrift is designed so that:

- **No production DDL or production data writes are possible.** There is no tool,
  permission scope, credential, or UI control for them, and attempted production writes
  are rejected before any target connection is used.
- Production inspection uses plain `EXPLAIN (FORMAT JSON)` only; `EXPLAIN ANALYZE` is
  forbidden in production and in the sandbox workflow.
- The database inspector accepts typed, allowlisted, parameterized requests only; it never
  accepts an arbitrary SQL string.
- Tenant isolation is enforced on every request and tool call; denials do not disclose
  resource existence.
- Secrets never enter prompts, logs, traces, source control, or user-visible evidence.

See `docs/security.md` for the full threat model and `docs/constitution.md` for the
binding engineering contract.