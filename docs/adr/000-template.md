# ADR-NNNN — <short decision title>

- **Status:** Proposed | Accepted | Rejected | Superseded
- **Date:** YYYY-MM-DD
- **Decision owners:** <roles/names>
- **Related spec/tasks:** <IDs>
- **Supersedes:** <ADR ID or None>

## Context

Describe the problem, constraints, operational context, and evidence that make a decision necessary. Include links to relevant tests, benchmark runs, incidents, or vendor documentation.

## Decision

State the chosen option in concrete, testable terms. Identify the modules, database objects, permission scopes, and deployment boundaries affected.

## Alternatives considered

| Option | Advantages | Disadvantages | Reason accepted/rejected |
|---|---|---|---|
| Option A | | | |
| Option B | | | |

## Consequences

### Positive
- 

### Negative / trade-offs
- 

### Security and privacy impact
- Tenant isolation:
- Authorization/autonomy tier:
- Data egress/retention:
- Secrets/credentials:
- Threat-model changes:

### Reliability and operability
- Failure modes:
- Recovery/rollback:
- Observability/alerts:
- Cost/latency/resource impact:

## Verification

List exact automated tests, benchmark cases, manual review steps, and CI gates required before this decision is considered implemented.

```bash
# Replace with exact reproducible commands.
```

## Rollback / migration plan

Describe how to revert or migrate existing state safely. State whether rollback is reversible, compensating, or requires backup/restore.

## Approval record

- **Human approver:** <role/name>
- **Approval date:** YYYY-MM-DD
- **Evidence/PR:** <link or identifier>
