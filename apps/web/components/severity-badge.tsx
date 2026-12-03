import { cn } from "@/lib/utils";

const STYLES: Record<string, string> = {
  CRITICAL: "border-destructive/60 bg-destructive/15 text-destructive",
  HIGH: "border-destructive/40 bg-destructive/10 text-red-300",
  MEDIUM: "border-warning/40 bg-warning/10 text-warning",
  LOW: "border-border-strong bg-secondary text-secondary-foreground",
  INFO: "border-border bg-secondary text-muted-foreground",
};

export function SeverityBadge({ severity, className }: { severity: string; className?: string }) {
  const style = STYLES[severity?.toUpperCase()] ?? STYLES.INFO;
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-sm border px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider",
        style,
        className,
      )}
    >
      {severity || "INFO"}
    </span>
  );
}
