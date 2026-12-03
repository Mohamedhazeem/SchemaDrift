import { cn } from "@/lib/utils";
import type { AnalysisStatus, ReportStatus } from "@/features/analysis/types";

const STYLES: Record<string, string> = {
  complete: "border-success/40 bg-success/10 text-success",
  partial: "border-warning/40 bg-warning/10 text-warning",
  failed: "border-destructive/40 bg-destructive/10 text-destructive",
  cancelled: "border-border bg-secondary text-muted-foreground",
  awaiting_approval: "border-warning/40 bg-warning/10 text-warning",
  queued: "border-border-strong bg-secondary text-muted-foreground",
  running: "border-primary/40 bg-primary/10 text-primary",
};

const LABELS: Record<string, string> = {
  complete: "Complete",
  partial: "Partial",
  failed: "Failed",
  cancelled: "Cancelled",
  awaiting_approval: "Awaiting approval",
  queued: "Queued",
  running: "Running",
};

export function StatusBadge({ status, className }: { status: AnalysisStatus | ReportStatus | string; className?: string }) {
  const style = STYLES[status] ?? "border-border bg-secondary text-muted-foreground";
  const label = LABELS[status] ?? status;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium uppercase tracking-wider",
        style,
        className,
      )}
    >
      <span aria-hidden className="size-1.5 rounded-full bg-current opacity-80" />
      {label}
    </span>
  );
}
