# Support

**Project:** SchemaDrift

## Getting help

- **Documentation:** Start with `docs/SETUP.md` for local setup, `docs/usage.md` for the
  operator walkthrough, `docs/deploy.md` for deployment, and `docs/architecture.md` for
  component boundaries.
- **Bugs and feature requests:** Open a GitHub issue with a clear title, reproduction
  steps, expected vs. actual behavior, and the relevant version/commit.
- **Security vulnerabilities:** Do **not** open a public issue. Follow
  `docs/support/SECURITY.md` for private reporting.

## Before filing an issue

- Confirm you are on a supported version and have read the relevant doc.
- Reduce the problem to a minimal, synthetic reproduction. Never attach real production
  data, secrets, DSNs, or personal data.
- Search existing issues to avoid duplicates.

## Support boundaries

SchemaDrift is a migration-risk analysis and review assistant. It is **not** a production
migration runner, a general-purpose SQL editor, or a replacement for staging, load tests,
backups, or on-call review. Support requests to run production DDL, add an arbitrary SQL
endpoint, or bypass an approval gate are out of scope and will be declined.

## Response expectations

Support is provided on a best-effort, community basis. Maintainers aim to respond to
actionable issues in a reasonable timeframe but do not commit to a fixed SLA for the
public demo.