"use client";

import { useState } from "react";

import type { AnalysisResponse, Evidence, Finding, Report, ReportStatus } from "./types";

const STATUS_LABEL: Record<ReportStatus | "queued" | "running", string> = {
  complete: "Complete",
  partial: "Partial",
  failed: "Failed",
  awaiting_approval: "Awaiting approval",
  cancelled: "Cancelled",
  queued: "Queued",
  running: "Running",
};

const STATUS_MESSAGE: Partial<Record<ReportStatus | "queued" | "running", string>> = {
  failed: "Analysis failed. No report was produced.",
  awaiting_approval: "Report incomplete: awaiting approval.",
  cancelled: "Analysis cancelled. No report was produced.",
  queued: "Report not available yet.",
  running: "Report not available yet.",
};

const REVERSIBILITY_LABEL: Record<string, string> = {
  reversible: "Reversible",
  forward_fix_only: "Forward fix only",
  backup_restore_required: "Backup or restore required",
  unknown: "Unknown",
};

function findingCount(report: Report): number {
  const value = report.summary.findings;
  return typeof value === "number" ? value : report.findings.length;
}

function EvidenceDetail({ evidence }: { evidence: Evidence }) {
  return (
    <dl>
      <dt>Evidence type</dt>
      <dd>{evidence.evidenceType}</dd>
      <dt>Validity</dt>
      <dd>{evidence.validity}</dd>
      <dt>Observed at</dt>
      <dd>{evidence.observedAt}</dd>
      <dt>Content hash</dt>
      <dd>{evidence.contentHash}</dd>
      {evidence.redactedExcerpt ? (
        <>
          <dt>Redacted excerpt</dt>
          <dd>{evidence.redactedExcerpt}</dd>
        </>
      ) : null}
      <dt>Source</dt>
      <dd>{JSON.stringify(evidence.sourceRef)}</dd>
    </dl>
  );
}

function FindingRow({
  finding,
  selectedEvidenceId,
  onSelectEvidence,
}: {
  finding: Finding;
  selectedEvidenceId: string | null;
  onSelectEvidence: (id: string) => void;
}) {
  return (
    <li>
      <h4>
        {finding.ruleId}: {finding.title}
      </h4>
      <p>
        Severity {finding.severity} · status {finding.status} · confidence {finding.confidence}
      </p>
      <p data-reversibility={finding.reversibility}>
        Reversibility: {REVERSIBILITY_LABEL[finding.reversibility] ?? finding.reversibility}
      </p>
      <p>{finding.summary}</p>
      {finding.evidenceIds.length === 0 ? (
        <p role="note">No evidence attached; this finding is not verified safe.</p>
      ) : (
        <p>
          Evidence:{" "}
          {finding.evidenceIds.map((id) => (
            <button
              key={id}
              type="button"
              aria-pressed={selectedEvidenceId === id}
              onClick={() => onSelectEvidence(id)}
            >
              {id}
            </button>
          ))}
        </p>
      )}
      {finding.unresolvedAssumptions.length > 0 ? (
        <p>Unresolved: {finding.unresolvedAssumptions.join("; ")}</p>
      ) : null}
    </li>
  );
}

function ReportBody({ report }: { report: Report }) {
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);
  const activeEvidenceId = selectedEvidenceId ?? report.evidence[0]?.id ?? null;
  const activeEvidence = report.evidence.find((item) => item.id === activeEvidenceId) ?? null;
  const targetMajor = report.coverage.targetMajor;
  const statements = Array.isArray(report.coverage.statements)
    ? report.coverage.statements.length
    : undefined;

  return (
    <div>
      {report.status === "partial" ? (
        <p role="note">Partial report — incomplete and not proof of safety.</p>
      ) : null}
      <p>Summary: {findingCount(report)} finding(s).</p>
      <p>Overall risk: {report.overallRisk}</p>
      <h3>Findings</h3>
      <ul>
        {report.findings.map((finding) => (
          <FindingRow
            key={finding.id}
            finding={finding}
            selectedEvidenceId={activeEvidenceId}
            onSelectEvidence={setSelectedEvidenceId}
          />
        ))}
      </ul>
      <h3>Evidence</h3>
      {activeEvidence ? (
        <EvidenceDetail evidence={activeEvidence} />
      ) : (
        <p role="note">No evidence records were produced; nothing here is verified safe.</p>
      )}
      <h3>Coverage</h3>
      <p>
        Target major: {String(targetMajor)}
        {statements === undefined ? "" : ` · statements: ${statements}`}
      </p>
      <h3>Limitations</h3>
      <ul>
        {report.limitations.map((limitation) => (
          <li key={limitation}>{limitation}</li>
        ))}
      </ul>
    </div>
  );
}

export interface ReportViewProps {
  analysis: AnalysisResponse | null;
}

export function ReportView({ analysis }: ReportViewProps) {
  if (!analysis) {
    return (
      <section>
        <h2>Analysis report</h2>
        <p role="note">No analysis selected. Start an analysis to see its report.</p>
      </section>
    );
  }

  const label = STATUS_LABEL[analysis.status] ?? analysis.status;
  const message = STATUS_MESSAGE[analysis.status];

  return (
    <section>
      <h2>Analysis report</h2>
      <p data-status={analysis.status}>Status: {label}</p>
      {analysis.errorCode ? <p>Error code: {analysis.errorCode}</p> : null}
      {analysis.report ? (
        <ReportBody report={analysis.report} />
      ) : (
        <p role="note">{message ?? "Report not available."}</p>
      )}
    </section>
  );
}