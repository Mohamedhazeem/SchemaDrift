// Browser-side client for the BFF layer. All calls are same-origin (/api/*);
// the BFF attaches the session bearer token to the upstream FastAPI request.

import type {
  AnalysisProgress,
  AnalysisResponse,
  AnalysisStatus,
  Confidence,
  Evidence,
  EvidenceType,
  EvidenceValidity,
  Finding,
  FindingStatus,
  Report,
  ReportStatus,
  Reversibility,
  Severity,
} from "@/features/analysis/types";

export interface AnalysisSummary {
  analysisId: string;
  status: AnalysisStatus;
  projectId: string;
  createdAt: string;
  completedAt: string | null;
  errorCode: string | null;
}

export interface AnalysisListPage {
  items: AnalysisSummary[];
  hasMore: boolean;
}

export interface HealthStatus {
  status: string;
  database_configured?: boolean;
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asString(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function asNullableString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asStringArray(value: unknown): string[] {
  return asArray(value).filter((item): item is string => typeof item === "string");
}

function asRecordArray(value: unknown): Record<string, unknown>[] {
  return asArray(value).map(asRecord);
}

function asNullableRecord(value: unknown): Record<string, unknown> | null {
  return value === null || value === undefined ? null : asRecord(value);
}

function normalizeFinding(raw: unknown): Finding {
  const value = asRecord(raw);
  return {
    id: asString(value.id),
    ruleId: asString(value.rule_id),
    title: asString(value.title),
    severity: asString(value.severity).toLowerCase() as Severity,
    confidence: asString(value.confidence).toLowerCase() as Confidence,
    status: asString(value.status).toLowerCase() as FindingStatus,
    summary: asString(value.summary),
    affectedObjects: asRecordArray(value.affected_objects),
    sourceSpan: asNullableRecord(value.source_span),
    evidenceIds: asStringArray(value.evidence_ids),
    recommendation: asRecord(value.recommendation),
    reversibility: asString(value.reversibility).toLowerCase() as Reversibility,
    unresolvedAssumptions: asStringArray(value.unresolved_assumptions),
  };
}

function normalizeEvidence(raw: unknown): Evidence {
  const value = asRecord(raw);
  return {
    id: asString(value.id),
    analysisId: asString(value.analysis_id),
    evidenceType: asString(value.evidence_type) as EvidenceType,
    sourceRef: asRecord(value.source_ref),
    observedAt: asString(value.observed_at),
    sourceVersion: asNullableString(value.source_version),
    contentHash: asString(value.content_hash),
    redactedExcerpt: asNullableString(value.redacted_excerpt),
    structuredValue: asRecord(value.structured_value),
    validity: asString(value.validity).toLowerCase() as EvidenceValidity,
  };
}

function normalizeReport(raw: unknown): Report | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  const value = asRecord(raw);
  return {
    schemaVersion: asString(value.schema_version),
    analysisId: asString(value.analysis_id),
    status: asString(value.status).toLowerCase() as ReportStatus,
    summary: asRecord(value.summary),
    overallRisk: asString(value.overall_risk),
    findings: asArray(value.findings).map(normalizeFinding),
    evidence: asArray(value.evidence).map(normalizeEvidence),
    coverage: asRecord(value.coverage),
    limitations: asStringArray(value.limitations),
    snapshotIds: asRecord(value.snapshot_ids),
    proposedPlan: asNullableRecord(value.proposed_plan),
    sandboxResults: asNullableRecord(value.sandbox_results),
    approvalHistory: asRecordArray(value.approval_history),
    auditRefs: asStringArray(value.audit_refs),
    contentHash: asString(value.content_hash),
  };
}

function normalizeAnalysisResponse(raw: unknown): AnalysisResponse {
  const value = asRecord(raw);
  return {
    analysisId: asString(value.analysis_id),
    tenantId: asString(value.tenant_id),
    projectId: asString(value.project_id),
    status: asString(value.status).toLowerCase() as AnalysisStatus,
    createdAt: asString(value.created_at),
    completedAt: asNullableString(value.completed_at),
    errorCode: asNullableString(value.error_code),
    coverage: asRecord(value.coverage),
    report: normalizeReport(value.report),
  };
}

function normalizeSummary(raw: unknown): AnalysisSummary {
  const value = asRecord(raw);
  return {
    analysisId: asString(value.analysis_id),
    status: asString(value.status).toLowerCase() as AnalysisStatus,
    projectId: asString(value.project_id),
    createdAt: asString(value.created_at),
    completedAt: asNullableString(value.completed_at),
    errorCode: asNullableString(value.error_code),
  };
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
  ) {
    super(`API request failed with ${status} (${code})`);
    this.name = "ApiError";
  }
}

async function parseError(response: Response): Promise<never> {
  let code = "unknown";
  try {
    const body = (await response.json()) as unknown;
    const detail = asRecord(asRecord(body).detail);
    code = asString(detail.code) || asString(asRecord(body).error) || code;
  } catch {
    // non-JSON body: keep generic code
  }
  throw new ApiError(response.status, code);
}

async function readJson<T>(response: Response, normalize: (raw: unknown) => T): Promise<T> {
  if (!response.ok) await parseError(response);
  return normalize(await response.json());
}

export async function createAnalysis(form: FormData, signal?: AbortSignal): Promise<AnalysisResponse> {
  const response = await fetch("/api/analyses", { method: "POST", body: form, signal });
  return readJson(response, normalizeAnalysisResponse);
}

export async function listAnalyses(
  { limit = 20, offset = 0 }: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<AnalysisListPage> {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  const response = await fetch(`/api/analyses?${params}`, { signal });
  return readJson(response, (raw) => {
    const value = asRecord(raw);
    return {
      items: asArray(value.items).map(normalizeSummary),
      hasMore: Boolean(value.has_more),
    };
  });
}

export async function getAnalysis(id: string, signal?: AbortSignal): Promise<AnalysisResponse> {
  const response = await fetch(`/api/analyses/${encodeURIComponent(id)}`, { signal });
  return readJson(response, normalizeAnalysisResponse);
}

export function subscribeEvents(
  id: string,
  onProgress: (progress: AnalysisProgress) => void,
  onError?: () => void,
): () => void {
  const source = new EventSource(`/api/analyses/${encodeURIComponent(id)}/events`);
  const handle = (event: MessageEvent<string>): void => {
    try {
      const data = JSON.parse(event.data) as Record<string, unknown>;
      onProgress({ status: asString(data.status), threadId: asNullableString(data.thread_id) });
    } catch {
      onProgress({ status: "unknown", threadId: null });
    }
  };
  const onTerminal = (event: MessageEvent<string>): void => {
    handle(event);
    source.close();
  };
  source.addEventListener("progress", handle as EventListener);
  source.addEventListener("terminal", onTerminal as EventListener);
  if (onError) source.addEventListener("error", onError);
  return () => source.close();
}
