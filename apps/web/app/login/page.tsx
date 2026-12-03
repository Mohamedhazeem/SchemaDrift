import type { Metadata } from "next";
import { LoginForm } from "./login-form";

export const metadata: Metadata = {
  title: "Sign in",
  description: "Sign in to the SchemaDrift console.",
  robots: { index: false, follow: false },
};

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string }>;
}) {
  const { next } = await searchParams;
  const devEnabled = process.env.DEV_AUTH_ENABLED === "1";

  return (
    <main className="relative grid min-h-dvh grid-cols-1 lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between overflow-hidden border-r border-border bg-card p-10 lg:flex">
        <div aria-hidden className="absolute inset-0 bg-blueprint-grid opacity-80" />
        <div aria-hidden className="absolute -left-40 top-1/3 h-96 w-96 rounded-full bg-[radial-gradient(closest-side,rgba(245,176,76,0.12),transparent)] blur-3xl" />
        <div className="relative flex items-center gap-2.5">
          <svg width="26" height="26" viewBox="0 0 32 32" role="img" aria-label="SchemaDrift logo">
            <rect width="32" height="32" rx="7" fill="#161b26" stroke="#2b3446" />
            <path d="M8 23V9h4.6c3.9 0 6.4 2.6 6.4 7s-2.5 7-6.4 7H8z" fill="none" stroke="#F5B04C" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
            <path d="M15.5 19.5 24 25m-8.5-11L24 7" stroke="#F5B04C" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="font-mono text-[15px] font-medium tracking-tight">schemadrift</span>
        </div>
        <div className="relative max-w-md">
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-primary">Migration review, before it ships</p>
          <h1 className="mt-4 text-balance text-4xl font-semibold leading-[1.1] tracking-tight text-foreground">
            Every ALTER, accounted for.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
            Deterministic parsing, evidence-linked findings, and a disposable sandbox rehearsal —
            so a risky migration never reaches production unnoticed.
          </p>
        </div>
        <p className="relative font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
          Tenant-isolated · Audit-logged · No production writes
        </p>
      </div>
      <div className="flex items-center justify-center p-6 sm:p-10">
        <LoginForm next={next ?? "/analyses"} devAuthEnabled={devEnabled} />
      </div>
    </main>
  );
}
