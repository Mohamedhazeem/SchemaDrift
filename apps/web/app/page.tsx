"use client";

import { useState } from "react";

import { ReportView } from "../features/analysis/report-view";
import { SubmitForm } from "../features/analysis/submit-form";
import type { AnalysisResponse } from "../features/analysis/types";

export default function Home() {
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);

  return (
    <main>
      <h1>SchemaDrift</h1>
      <p>PostgreSQL migration risk analysis and review.</p>
      <SubmitForm onCreated={setAnalysis} />
      <ReportView analysis={analysis} />
    </main>
  );
}