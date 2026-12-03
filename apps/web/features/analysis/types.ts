export type AnalysisStatus =
  | "queued"
  | "running"
  | "partial"
  | "complete"
  | "awaiting_approval"
  | "failed"
  | "cancelled";

export type ReportStatus =
  | "complete"
  | "partial"
  | "failed"
  | "awaiting_approval"
  | "cancelled";

export type Severity = "critical" | "high" | "medium" | "low" | "info";

export type Confidence = "high" | "medium" | "low" | "unknown";

export type FindingStatus = "confirmed" | "likely" | "unknown" | "not_applicable";

export type Reversibility =
  | "reversible"
  | "forward_fix_only"
  | "backup_restore_required"
  | "unknown";

export type EvidenceType =
  | "migration_ast"
  | "catalog"
  | "query_stat"
  | "activity_snapshot"
  | "repository_reference"
  | "runbook"
  | "sandbox_plan"
  | "rule_calculation";

export type EvidenceValidity = "valid" | "partial" | "stale" | "conflicted" | "invalid";

export interface Evidence {
  id: string;
  analysisId: string;
  evidenceType: EvidenceType;
  sourceRef: Record<string, unknown>;
  observedAt: string;
  sourceVersion: string | null;
  contentHash: string;
  redactedExcerpt: string | null;
  structuredValue: Record<string, unknown>;
  validity: EvidenceValidity;
}

export interface Finding {
  id: string;
  ruleId: string;
  title: string;
  severity: Severity;
  confidence: Confidence;
  status: FindingStatus;
  summary: string;
  affectedObjects: Record<string, unknown>[];
  sourceSpan: Record<string, unknown> | null;
  evidenceIds: string[];
  recommendation: Record<string, unknown>;
  reversibility: Reversibility;
  unresolvedAssumptions: string[];
}

export interface SandboxResults {
  [key: string]: unknown;
}

export interface Report {
  schemaVersion: string;
  analysisId: string;
  status: ReportStatus;
  summary: Record<string, unknown>;
  overallRisk: string;
  findings: Finding[];
  evidence: Evidence[];
  coverage: Record<string, unknown>;
  limitations: string[];
  snapshotIds: Record<string, unknown>;
  proposedPlan: Record<string, unknown> | null;
  sandboxResults: SandboxResults | null;
  approvalHistory: Record<string, unknown>[];
  auditRefs: string[];
  contentHash: string;
}

export interface AnalysisResponse {
  analysisId: string;
  tenantId: string;
  projectId: string;
  status: AnalysisStatus;
  createdAt: string;
  completedAt: string | null;
  errorCode: string | null;
  coverage: Record<string, unknown>;
  report: Report | null;
}

export interface AnalysisProgress {
  status: string;
  threadId: string | null;
}