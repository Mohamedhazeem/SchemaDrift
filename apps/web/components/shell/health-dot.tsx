"use client";

import { useEffect, useState } from "react";

type Health = "checking" | "ok" | "degraded" | "down";

const LABEL: Record<Health, string> = {
  checking: "Checking API…",
  ok: "API + database reachable",
  degraded: "API reachable, database not configured",
  down: "API unreachable",
};

export function HealthDot() {
  const [health, setHealth] = useState<Health>("checking");

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function poll() {
      try {
        const response = await fetch("/api/health", { cache: "no-store" });
        const body = (await response.json()) as { status?: string; database_configured?: boolean };
        if (cancelled) return;
        if (!response.ok) setHealth("down");
        else if (body.database_configured === false) setHealth("degraded");
        else setHealth("ok");
      } catch {
        if (!cancelled) setHealth("down");
      }
      if (!cancelled) timer = setTimeout(poll, 30_000);
    }

    poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, []);

  const color =
    health === "ok" ? "bg-success" : health === "degraded" ? "bg-warning" : health === "down" ? "bg-destructive" : "bg-muted-foreground";

  return (
    <span role="status" aria-live="polite" title={LABEL[health]} className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">
      <span aria-hidden className={`size-2 rounded-full ${color}`} />
      <span className="hidden sm:inline">{LABEL[health]}</span>
    </span>
  );
}
