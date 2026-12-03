import type { Metadata } from "next";
import { AnalysisDetail } from "@/components/analysis/analysis-detail";

export const metadata: Metadata = {
  title: "Analysis",
  description: "Evidence-linked migration report.",
};

export default async function AnalysisDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <div className="mx-auto w-full max-w-5xl">
      <AnalysisDetail analysisId={id} />
    </div>
  );
}
