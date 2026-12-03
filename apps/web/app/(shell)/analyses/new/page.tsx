import type { Metadata } from "next";
import { SubmitAnalysisForm } from "@/features/analysis/submit-analysis-form";

export const metadata: Metadata = {
  title: "New analysis",
  description: "Submit a PostgreSQL migration for deterministic review.",
};

export default function NewAnalysisPage() {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6">
      <div>
        <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">New analysis</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground">Submit a migration</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
          Upload a <code className="font-mono text-[12px] text-foreground">.sql</code> file. You will get a deterministic,
          evidence-linked report of what it does and what could break.
        </p>
      </div>
      <SubmitAnalysisForm />
    </div>
  );
}
