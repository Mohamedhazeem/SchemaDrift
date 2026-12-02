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
} from "../features/analysis/types";

export interface HealthStatus {
  status: string;
}

export interface ReadyStatus {
  status: string;
  database_configured: boolean;
}

const API_BASE_URL = process.env.API_BASE_URL ?? "http://localhost:8000";

export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export async function getLiveness(signal?: AbortSignal): Promise<HealthStatus> {
  const response = await fetch(apiUrl("/health/live"), { signal });
  if (!response.ok) {
    throw new Error(`liveness check failed with status ${response.status}`);
  }
  return (await response.json()) as HealthStatus;
}

export async function getReadiness(signal?: AbortSignal): Promise<ReadyStatus> {
  const response = await fetch(apiUrl("/health/ready"), { signal });
  if (!response.ok) {
    throw new Error(`readiness check failed with status ${response.status}`);
  }
  return (await response.json()) as ReadyStatus;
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
    severity: asString(value.severity) as Severity,
    confidence: asString(value.confidence) as Confidence,
    status: asString(value.status) as FindingStatus,
    summary: asString(value.summary),
    affectedObjects: asRecordArray(value.affected_objects),
    sourceSpan: asNullableRecord(value.source_span),
    evidenceIds: asStringArray(value.evidence_ids),
    recommendation: asRecord(value.recommendation),
    reversibility: asString(value.reversibility) as Reversibility,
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
    validity: asString(value.validity) as EvidenceValidity,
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
    status: asString(value.status) as ReportStatus,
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
    status: asString(value.status) as AnalysisStatus,
    createdAt: asString(value.created_at),
    completedAt: asNullableString(value.completed_at),
    errorCode: asNullableString(value.error_code),
    coverage: asRecord(value.coverage),
    report: normalizeReport(value.report),
  };
}

export async function createAnalysis(
  form: FormData,
  signal?: AbortSignal,
): Promise<AnalysisResponse> {
  const response = await fetch(apiUrl("/analyses"), {
    method: "POST",
    body: form,
    credentials: "include",
    signal,
  });
  if (!response.ok) {
    throw new Error(`analysis creation failed with status ${response.status}`);
  }
  return normalizeAnalysisResponse(await response.json());
}

export async function getAnalysis(id: string, signal?: AbortSignal): Promise<AnalysisResponse> {
  const response = await fetch(apiUrl(`/analyses/${encodeURIComponent(id)}`), {
    credentials: "include",
    signal,
  });
  if (!response.ok) {
    throw new Error(`analysis retrieval failed with status ${response.status}`);
  }
  return normalizeAnalysisResponse(await response.json());
}

export function subscribeEvents(
  id: string,
  onProgress: (progress: AnalysisProgress) => void,
  signal?: AbortSignal,
): EventSource {
  const source = new EventSource(apiUrl(`/analyses/${encodeURIComponent(id)}/events`), {
    withCredentials: true,
  });
  const handle = (event: MessageEvent<string>): void => {
    try {
      const data = JSON.parse(event.data) as Record<string, unknown>;
      onProgress({ status: asString(data.status), threadId: asNullableString(data.thread_id) });
    } catch {
      onProgress({ status: "unknown", threadId: null });
    }
  };
  source.addEventListener("progress", handle as EventListener);
  source.addEventListener("terminal", handle as EventListener);
  if (signal) {
    if (signal.aborted) {
      source.close();
    } else {
      signal.addEventListener("abort", () => source.close(), { once: true });
    }
  }
  return source;
}