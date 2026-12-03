import type { Metadata } from "next";
import { Suspense } from "react";
import Link from "next/link";
import { Plus } from "lucide-react";
import { AnalysisList } from "@/components/analysis/analysis-list";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "Analyses",
  description: "Every migration you have submitted for analysis, with status and results.",
};

export default function AnalysesPage() {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">Analyses</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground">Migration reviews</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Every submitted migration, analyzed deterministically against your schema evidence.
          </p>
        </div>
        <Button asChild>
          <Link href="/analyses/new">
            <Plus aria-hidden /> New analysis
          </Link>
        </Button>
      </div>
      <Suspense fallback={<Skeleton className="h-72 w-full rounded-xl" />}>
        <AnalysisList />
      </Suspense>
    </div>
  );
}
