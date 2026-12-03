"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

import { getAnalysis, subscribeEvents } from "@/lib/api";
import type { AnalysisResponse, AnalysisStatus, Evidence, Finding } from "@/features/analysis/types";
import { StatusBadge } from "@/components/status-badge";
import { SeverityBadge } from "@/components/severity-badge";
import { ErrorState } from "@/components/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const TERMINAL: readonly AnalysisStatus[] = ["complete", "partial", "failed", "cancelled", "awaiting_approval"];

function formatInstant(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" }).format(date);
}

function shortHash(hash: string): string {
  return hash.length > 16 ? `${hash.slice(0, 16)}…` : hash;
}

function SeverityCounts({ findings }: { findings: Finding[] }) {
  const order = ["critical", "high", "medium", "low", "info"] as const;
  const counts = new Map<string, number>();
  for (const finding of findings) {
    counts.set(finding.severity, (counts.get(finding.severity) ?? 0) + 1);
  }
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Findings by severity">
      {order.map((level) => {
        const count = counts.get(level);
        if (!count) return null;
        return (
          <span key={level} className="flex items-center gap-1.5 rounded-md border border-border bg-secondary px-2 py-1 font-mono text-[11px] uppercase tracking-wide text-muted-foreground">
            <SeverityBadge severity={level} /> × {count}
          </span>
        );
      })}
      {findings.length === 0 ? <span className="text-sm text-muted-foreground">No findings</span> : null}
    </div>
  );
}

function EvidenceCard({ evidence }: { evidence: Evidence }) {
  return (
    <li className="rounded-md border border-border bg-background/60 p-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-muted-foreground">
        <span className="text-primary">{evidence.evidenceType}</span>
        <span>{evidence.validity}</span>
        <span title={evidence.contentHash}>sha256 {shortHash(evidence.contentHash)}</span>
        <time dateTime={evidence.observedAt}>{formatInstant(evidence.observedAt)}</time>
      </div>
      {evidence.redactedExcerpt ? (
        <pre className="mt-2 max-w-full overflow-x-auto whitespace-pre-wrap break-words font-mono text-[11px] text-foreground/90">{evidence.redactedExcerpt}</pre>
      ) : null}
      <p className="mt-1.5 break-all font-mono text-[10px] text-muted-foreground">{JSON.stringify(evidence.sourceRef)}</p>
    </li>
  );
}

function FindingCard({
  finding,
  evidenceById,
  expanded,
  onToggle,
}: {
  finding: Finding;
  evidenceById: Map<string, Evidence>;
  expanded: boolean;
  onToggle: () => void;
}) {
  const evidence = finding.evidenceIds.map((id) => evidenceById.get(id)).filter((e): e is Evidence => Boolean(e));
  const action = typeof finding.recommendation?.action === "string" ? finding.recommendation.action : null;

  return (
    <li className="overflow-hidden rounded-xl border border-border bg-card">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="flex w-full items-start gap-3 px-4 py-4 text-left transition-colors hover:bg-accent/40"
      >
        <SeverityBadge severity={finding.severity} className="mt-0.5 shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block font-mono text-[11px] uppercase tracking-wider text-muted-foreground">{finding.ruleId}</span>
          <span className="mt-0.5 block text-sm font-semibold leading-snug text-foreground">{finding.title}</span>
          <span className="mt-1.5 block text-sm leading-snug text-muted-foreground">{finding.summary}</span>
        </span>
        {expanded ? <ChevronDown aria-hidden className="mt-1 size-4 shrink-0 text-muted-foreground" /> : <ChevronRight aria-hidden className="mt-1 size-4 shrink-0 text-muted-foreground" />}
      </button>
      {expanded ? (
        <div className="border-t border-border px-4 py-4">
          <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
            <div><dt className="text-muted-foreground">Confidence</dt><dd className="mt-0.5 font-medium text-foreground">{finding.confidence}</dd></div>
            <div><dt className="text-muted-foreground">Status</dt><dd className="mt-0.5 font-medium text-foreground">{finding.status}</dd></div>
            <div><dt className="text-muted-foreground">Reversibility</dt><dd className="mt-0.5 font-medium text-foreground">{finding.reversibility.replaceAll("_", " ")}</dd></div>
            <div><dt className="text-muted-foreground">Action</dt><dd className="mt-0.5 font-medium text-foreground">{action ?? "review"}</dd></div>
          </dl>
          {finding.unresolvedAssumptions.length > 0 ? (
            <div className="mt-3 rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
              <p className="font-semibold">Unresolved assumptions</p>
              <ul className="mt-1 list-disc pl-4">{finding.unresolvedAssumptions.map((item) => <li key={item}>{item}</li>)}</ul>
            </div>
          ) : null}
          {evidence.length > 0 ? (
            <div className="mt-3">
              <p className="mb-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">Evidence ({evidence.length})</p>
              <ul className="flex flex-col gap-2">{evidence.map((item) => <EvidenceCard key={item.id} evidence={item} />)}</ul>
            </div>
          ) : (
            <p className="mt-3 text-xs text-muted-foreground">No evidence attached — treat this finding as advisory.</p>
          )}
        </div>
      ) : null}
    </li>
  );
}

function DetailBlock({ label, value }: { label: string; value: unknown }) {
  return (
    <details className="rounded-xl border border-border bg-card p-4">
      <summary className="cursor-pointer font-mono text-xs uppercase tracking-[0.18em] text-muted-foreground">{label}</summary>
      <pre className="mt-3 overflow-x-auto whitespace-pre-wrap break-words text-xs text-muted-foreground">{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}

export function AnalysisDetail({ analysisId }: { analysisId: string }) {
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const isTerminal = analysis ? TERMINAL.includes(analysis.status) : false;

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const next = await getAnalysis(analysisId, signal);
      setAnalysis(next);
      setError(null);
    } catch (cause) {
      if (signal?.aborted) return;
      setError(cause instanceof Error ? cause.message : "Failed to load analysis");
    }
  }, [analysisId]);

  useEffect(() => {
    const controller = new AbortController();
    const run = async () => {
      await load(controller.signal);
    };
    void run();
    return () => controller.abort();
  }, [load]);

  useEffect(() => {
    if (!analysis || isTerminal) return;
    const unsubscribe = subscribeEvents(
      analysisId,
      () => void load(),
      () => undefined,
    );
    const poll = setInterval(() => void load(), 2500);
    return () => {
      unsubscribe();
      clearInterval(poll);
    };
  }, [analysis, isTerminal, analysisId, load]);

  const evidenceById = useMemo(
    () => new Map((analysis?.report?.evidence ?? []).map((item) => [item.id, item])),
    [analysis?.report?.evidence],
  );

  if (error && !analysis) {
    return <ErrorState body={`Could not load this analysis (${error}).`} retry={() => void load()} />;
  }
  if (!analysis) {
    return (
      <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading analysis">
        <Skeleton className="h-10 w-2/3" />
        <Skeleton className="h-24 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  }

  const report = analysis.report;
  const coverage = analysis.coverage as Record<string, unknown>;
  const statementCount = Array.isArray(coverage.statements) ? (coverage.statements as unknown[]).length : 0;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <Link href="/analyses" className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground">
            <ArrowLeft aria-hidden className="size-3.5" /> All analyses
          </Link>
          <h1 className="mt-2 text-xl font-semibold tracking-tight text-foreground sm:text-2xl">Migration analysis</h1>
          <p className="mt-1 font-mono text-[11px] text-muted-foreground">
            <button type="button" onClick={() => { void navigator.clipboard?.writeText(analysis.analysisId); setCopied(true); setTimeout(() => setCopied(false), 1500); }} className="inline-flex items-center gap-1.5 rounded px-1 py-0.5 transition-colors hover:text-foreground" aria-label="Copy analysis ID">
              {analysis.analysisId}
              {copied ? <Check aria-hidden className="size-3 text-success" /> : <Copy aria-hidden className="size-3" />}
            </button>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={analysis.status} />
          <Button variant="outline" size="sm" disabled={!report} onClick={() => {
            if (!report) return;
            const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
            const url = URL.createObjectURL(blob);
            const anchor = document.createElement("a");
            anchor.href = url;
            anchor.download = `analysis-${analysis.analysisId}.json`;
            anchor.click();
            URL.revokeObjectURL(url);
          }}>
            <Download aria-hidden /> Report JSON
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 text-xs text-muted-foreground sm:grid-cols-4">
        <div className="rounded-lg border border-border bg-card p-3"><p className="font-mono uppercase tracking-wider">Created</p><p className="mt-1 font-sans text-sm text-foreground">{formatInstant(analysis.createdAt)}</p></div>
        <div className="rounded-lg border border-border bg-card p-3"><p className="font-mono uppercase tracking-wider">Completed</p><p className="mt-1 font-sans text-sm text-foreground">{formatInstant(analysis.completedAt)}</p></div>
        <div className="rounded-lg border border-border bg-card p-3"><p className="font-mono uppercase tracking-wider">Statements</p><p className="mt-1 font-mono text-sm text-foreground">{statementCount}</p></div>
        <div className="rounded-lg border border-border bg-card p-3"><p className="font-mono uppercase tracking-wider">Target</p><p className="mt-1 font-mono text-sm text-foreground">PG {String(coverage.target_major ?? "18")} · parser 1.0</p></div>
      </div>

      {analysis.status === "queued" || analysis.status === "running" ? (
        <div className="flex items-center gap-3 rounded-xl border border-primary/30 bg-primary/5 px-4 py-3 text-sm text-primary" role="status" aria-live="polite">
          <span className="size-2.5 animate-pulse rounded-full bg-primary" aria-hidden />
          Analysis in progress — this page updates automatically.
        </div>
      ) : null}

      {analysis.status === "failed" ? (
        <ErrorState title="Analysis failed" body={analysis.errorCode ? `The pipeline stopped with error code ${analysis.errorCode}.` : "The pipeline stopped unexpectedly."} retry={() => void load()} />
      ) : null}

      {report ? (
        <>
          <section aria-labelledby="risk-heading" className={cn(
            "rounded-xl border p-5",
            report.overallRisk.toLowerCase() === "critical" || report.overallRisk.toLowerCase() === "high"
              ? "border-destructive/40 bg-destructive/5"
              : "border-border bg-card",
          )}>
            <div className="flex flex-wrap items-center gap-4">
              {report.overallRisk.toLowerCase() === "info" ? (
                <ShieldCheck aria-hidden className="size-8 text-success" />
              ) : (
                <ShieldAlert aria-hidden className="size-8 text-warning" />
              )}
              <div>
                <p id="risk-heading" className="font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">Overall risk</p>
                <p className="text-2xl font-semibold uppercase tracking-wide text-foreground">{report.overallRisk}</p>
              </div>
              <div className="ml-auto">
                <SeverityCounts findings={report.findings} />
              </div>
            </div>
          </section>

          {report.limitations.length > 0 ? (
            <div role="note" className="rounded-lg border border-warning/30 bg-warning/5 px-4 py-3 text-sm text-warning">
              <p className="font-semibold">Limitations</p>
              <ul className="mt-1 list-disc pl-5 leading-relaxed">
                {report.limitations.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          ) : null}

          <section aria-labelledby="findings-heading">
            <h2 id="findings-heading" className="mb-3 text-lg font-semibold text-foreground">
              Findings <span className="font-mono text-sm text-muted-foreground">({report.findings.length})</span>
            </h2>
            <ul className="flex flex-col gap-3">
              {report.findings.map((finding) => (
                <FindingCard
                  key={finding.id}
                  finding={finding}
                  evidenceById={evidenceById}
                  expanded={expanded === finding.id}
                  onToggle={() => setExpanded((current) => (current === finding.id ? null : finding.id))}
                />
              ))}
            </ul>
          </section>

          {report.sandboxResults ? (
            <details className="rounded-xl border border-border bg-card p-4">
              <summary className="cursor-pointer font-mono text-xs uppercase tracking-[0.18em] text-muted-foreground">Sandbox results</summary>
              <pre className="mt-3 overflow-x-auto text-xs text-muted-foreground">{JSON.stringify(report.sandboxResults, null, 2)}</pre>
            </details>
          ) : null}

          <DetailBlock label="Coverage detail" value={report.coverage} />
          {report.snapshotIds && Object.keys(report.snapshotIds).length > 0 ? (
            <DetailBlock label="Snapshot ids" value={report.snapshotIds} />
          ) : null}
          {report.proposedPlan ? <DetailBlock label="Proposed plan" value={report.proposedPlan} /> : null}
          {report.approvalHistory.length > 0 ? (
            <DetailBlock label="Approval history" value={report.approvalHistory} />
          ) : null}
          {report.auditRefs.length > 0 ? (
            <DetailBlock label="Audit refs" value={report.auditRefs} />
          ) : null}
        </>
      ) : !isTerminal ? null : (
        <ErrorState title="Report not available" body="This analysis finished without producing a report. Check the limitations above or re-run the migration." />
      )}
    </div>
  );
}
