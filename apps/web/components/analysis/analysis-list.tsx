"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, FileSearch, Plus } from "lucide-react";
import { listAnalyses, type AnalysisSummary } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";

const PAGE_SIZE = 20;

function formatInstant(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function AnalysisList() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const offset = Math.max(0, Number.parseInt(searchParams.get("offset") ?? "0", 10) || 0);
  const [pages, setPages] = useState<Record<number, { items: AnalysisSummary[]; hasMore: boolean }>>({});
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    listAnalyses({ limit: PAGE_SIZE, offset })
      .then((page) => {
        if (cancelled) return;
        setPages((current) => ({ ...current, [offset]: page }));
        setError(null);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Failed to load analyses");
      });
    return () => {
      cancelled = true;
    };
  }, [offset, reloadKey]);

  const current = pages[offset];
  const items = current?.items ?? null;
  const hasMore = current?.hasMore ?? false;

  const setOffset = (next: number) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("offset", String(Math.max(0, next)));
    router.replace(`/analyses?${params.toString()}`, { scroll: false });
  };

  if (error && items === null) {
    return <ErrorState body={`Could not load analyses (${error}).`} retry={() => setReloadKey((key) => key + 1)} />;
  }

  if (items === null) {
    return (
      <div className="overflow-hidden rounded-xl border border-border" aria-busy="true" aria-label="Loading analyses">
        <div className="border-b border-border px-5 py-3">
          <Skeleton className="h-4 w-40" />
        </div>
        {Array.from({ length: 5 }).map((_, index) => (
          <div key={index} className="flex items-center gap-4 border-b border-border px-5 py-4 last:border-0">
            <Skeleton className="h-5 w-24" />
            <Skeleton className="h-4 w-40" />
            <Skeleton className="ml-auto h-4 w-32" />
          </div>
        ))}
      </div>
    );
  }

  if (items.length === 0 && offset === 0) {
    return (
      <EmptyState
        icon={FileSearch}
        title="No analyses yet"
        body="Submit your first migration and SchemaDrift will parse it, trace the evidence, and report the risk before it reaches production."
        action={
          <Button asChild>
            <Link href="/analyses/new">
              <Plus aria-hidden /> New analysis
            </Link>
          </Button>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">Recent migration analyses</caption>
          <thead>
            <tr className="border-b border-border bg-card/60 text-left font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">
              <th scope="col" className="px-4 py-3">Status</th>
              <th scope="col" className="px-4 py-3">Created</th>
              <th scope="col" className="px-4 py-3">Analysis ID</th>
              <th scope="col" className="px-4 py-3 text-right"><span className="sr-only">Open</span></th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.analysisId} className="border-b border-border transition-colors last:border-0 hover:bg-accent/40">
                <td className="px-4 py-3">
                  <StatusBadge status={item.status} />
                </td>
                <td className="px-4 py-3 text-muted-foreground">
                  <time dateTime={item.createdAt} title={item.createdAt}>
                    {formatInstant(item.createdAt)}
                  </time>
                </td>
                <td className="max-w-[16rem] truncate px-4 py-3 font-mono text-xs text-foreground" title={item.analysisId}>
                  {item.analysisId}
                </td>
                <td className="px-4 py-3 text-right">
                  <Link
                    href={`/analyses/${item.analysisId}`}
                    className="inline-flex items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
                    aria-label={`Open analysis ${item.analysisId}`}
                  >
                    Open
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <span className="font-mono text-xs">offset {offset}</span>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE_SIZE)}>
            <ChevronLeft aria-hidden /> Previous
          </Button>
          <Button variant="outline" size="sm" disabled={!hasMore} onClick={() => setOffset(offset + PAGE_SIZE)}>
            Next <ChevronRight aria-hidden />
          </Button>
        </div>
      </div>
    </div>
  );
}
