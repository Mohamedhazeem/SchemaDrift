import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { AnalysisResponse, Finding, Report, ReportStatus } from "./types";
import { ReportView } from "./report-view";

const finding: Finding = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  ruleId: "DESTRUCTIVE_DROP_COLUMN",
  title: "DROP COLUMN on users.legacy_flag",
  severity: "high",
  confidence: "high",
  status: "confirmed",
  summary: "Parsed statement DROP COLUMN targets users.legacy_flag.",
  affectedObjects: [{ kind: "column", name: "users.legacy_flag" }],
  sourceSpan: { start: 0, end: 42, line: 1, column: 1 },
  evidenceIds: ["bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"],
  recommendation: { action: "expand_contract" },
  reversibility: "backup_restore_required",
  unresolvedAssumptions: ["No target schema evidence was inspected."],
};

const report: Report = {
  schemaVersion: "1.0.0",
  analysisId: "11111111-1111-4111-8111-111111111111",
  status: "complete",
  summary: { findings: 1 },
  overallRisk: "high",
  findings: [finding],
  evidence: [
    {
      id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      analysisId: "11111111-1111-4111-8111-111111111111",
      evidenceType: "migration_ast",
      sourceRef: { kind: "migration", artifactRef: "run/migration.sql" },
      observedAt: "2026-12-02T15:00:00Z",
      sourceVersion: null,
      contentHash: "a".repeat(64),
      redactedExcerpt: null,
      structuredValue: {},
      validity: "valid",
    },
  ],
  coverage: { targetMajor: 18, statements: 1 },
  limitations: ["Static parse only; no live database evidence was collected."],
  snapshotIds: { repositorySnapshotId: null },
  proposedPlan: null,
  sandboxResults: null,
  approvalHistory: [],
  auditRefs: [],
  contentHash: "a".repeat(64),
};

const analysis: AnalysisResponse = {
  analysisId: report.analysisId,
  tenantId: "22222222-2222-4222-8222-222222222222",
  projectId: "33333333-3333-4333-8333-333333333333",
  status: "complete",
  createdAt: "2026-12-02T15:00:00Z",
  completedAt: "2026-12-02T15:00:08Z",
  errorCode: null,
  coverage: {},
  report,
};

const statuses: ReportStatus[] = [
  "complete",
  "partial",
  "failed",
  "awaiting_approval",
  "cancelled",
];

function withStatus(status: ReportStatus): AnalysisResponse {
  const hasReport = status === "complete" || status === "partial";
  return {
    ...analysis,
    status,
    report: hasReport ? { ...report, status } : null,
  };
}

describe("ReportView status", () => {
  it("renders each status distinctly", () => {
    const seen = new Set<string>();
    for (const status of statuses) {
      const html = renderToStaticMarkup(createElement(ReportView, { analysis: withStatus(status) }));
      expect(html).toContain(`data-status="${status}"`);
      seen.add(status);
    }
    expect(seen.size).toBe(5);
  });

  it("never presents failed, awaiting-approval, or cancelled as safe", () => {
    for (const status of ["failed", "awaiting_approval", "cancelled"] as ReportStatus[]) {
      const html = renderToStaticMarkup(
        createElement(ReportView, { analysis: withStatus(status) }),
      );
      expect(html).toMatch(/incomplete|no report|failed|cancelled|not available|pending/i);
    }
  });
});

describe("ReportView findings and evidence", () => {
  it("shows finding fields and evidence drill-down", () => {
    const html = renderToStaticMarkup(createElement(ReportView, { analysis }));
    expect(html).toContain(finding.ruleId);
    expect(html).toContain(finding.severity);
    expect(html).toContain(finding.reversibility);
    expect(html).toContain(finding.evidenceIds[0]);
    expect(html).toContain("migration_ast");
    expect(html).toContain("valid");
  });

  it("flags a finding with no evidence as not verified safe", () => {
    const noEvidence: Finding = { ...finding, evidenceIds: [] };
    const reportNoEvidence: Report = { ...report, findings: [noEvidence] };
    const html = renderToStaticMarkup(
      createElement(ReportView, { analysis: { ...analysis, report: reportNoEvidence } }),
    );
    expect(html).toMatch(/no evidence|not verified|not.*safe/i);
  });

  it("does not render secrets carried in the payload", () => {
    const leaky: Report = {
      ...report,
      coverage: { dsn: "postgres://admin:s3cr3t@db.internal:5432/prod" },
    };
    const html = renderToStaticMarkup(
      createElement(ReportView, { analysis: { ...analysis, report: leaky } }),
    );
    expect(html).not.toContain("s3cr3t");
    expect(html).not.toContain("postgres://admin");
  });
});

describe("ReportView sandbox results", () => {
  const sandboxResults = {
    status: "complete",
    indicative: true,
    environmentDifferences: [
      { kind: "version", target: "18.7", sandbox: "18.7" },
      { kind: "settings", detail: "work_mem differs" },
      { kind: "fixture", detail: "synthetic rows only" },
    ],
    statements: [
      { index: 0, statement: "ALTER TABLE users DROP COLUMN legacy_flag", planStatus: "plain_plan_only" },
    ],
  };

  function withSandbox(): AnalysisResponse {
    return {
      ...analysis,
      report: { ...report, sandboxResults },
    };
  }

  it("renders the indicative-only banner and never claims production proof", () => {
    const html = renderToStaticMarkup(createElement(ReportView, { analysis: withSandbox() }));
    expect(html).toContain("indicative");
    expect(html).toContain("not a benchmark or proof of production safety/performance");
    expect(html).not.toContain("production-safe");
    expect(html).not.toContain("verified safe in production");
  });

  it("lists environment differences and per-statement plan status", () => {
    const html = renderToStaticMarkup(createElement(ReportView, { analysis: withSandbox() }));
    expect(html).toContain("version");
    expect(html).toContain("settings");
    expect(html).toContain("fixture");
    expect(html).toContain("plain_plan_only");
  });

  it("omits the sandbox section when no sandbox results are present", () => {
    const html = renderToStaticMarkup(createElement(ReportView, { analysis }));
    expect(html).not.toContain("not a benchmark or proof of production safety/performance");
  });
});