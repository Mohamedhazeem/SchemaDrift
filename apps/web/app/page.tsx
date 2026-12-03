import Link from "next/link";
import { ArrowRight, FileSearch, FlaskConical, ShieldCheck, Terminal } from "lucide-react";

const capabilities = [
  {
    icon: FileSearch,
    title: "Deterministic parsing",
    body: "SQL is parsed with a real parser, never pattern-matched by a model. Rules fire the same way every run — every finding traces to a rule ID and a statement span.",
  },
  {
    icon: ShieldCheck,
    title: "Evidence-linked findings",
    body: "Every finding cites its evidence: catalog rows, query statistics, repository references. Absence of telemetry is reported as unknown, never as safe.",
  },
  {
    icon: FlaskConical,
    title: "Sandboxed validation",
    body: "Candidate migrations are rehearsed in a disposable, network-isolated PostgreSQL. Plans are compared, never executed against production.",
  },
] as const;

export default function LandingPage() {
  return (
    <main className="relative min-h-dvh overflow-hidden bg-background text-foreground">
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-blueprint-grid" />
      <div
        aria-hidden
        className="pointer-events-none absolute -top-40 left-1/2 h-96 w-[64rem] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,rgba(245,176,76,0.10),transparent)] blur-3xl"
      />

      <header className="relative mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Link href="/" className="flex items-center gap-2.5" aria-label="SchemaDrift home">
          <svg width="26" height="26" viewBox="0 0 32 32" role="img" aria-label="SchemaDrift logo">
            <rect width="32" height="32" rx="7" fill="#12161F" stroke="#2B3446" />
            <path d="M8 23V9h4.6c3.9 0 6.4 2.6 6.4 7s-2.5 7-6.4 7H8z" fill="none" stroke="#F5B04C" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
            <path d="M15.5 19.5 24 25m-8.5-11L24 7" stroke="#F5B04C" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="font-mono text-[15px] font-medium tracking-tight text-foreground">
            schemadrift
          </span>
        </Link>
        <nav className="flex items-center gap-2 text-sm">
          <Link
            href="/analyses"
            className="rounded-md px-3 py-2 text-muted-foreground transition-colors hover:text-foreground"
          >
            Analyses
          </Link>
          <Link
            href="/login"
            className="rounded-md border border-border-strong bg-secondary px-4 py-2 font-medium text-foreground transition-colors hover:border-primary/60 hover:text-primary"
          >
            Sign in
          </Link>
        </nav>
      </header>

      <section className="relative mx-auto grid max-w-6xl grid-cols-1 items-center gap-12 px-6 pb-20 pt-14 lg:grid-cols-2 lg:pt-20">
        <div>
          <p className="animate-reveal font-mono text-[11px] uppercase tracking-[0.22em] text-primary">
            PostgreSQL migration review
          </p>
          <h1 className="animate-reveal-late mt-4 max-w-xl text-balance text-5xl font-semibold leading-[1.04] tracking-tight text-foreground sm:text-6xl">
            Know what your migration breaks,{" "}
            <span className="text-primary">before it runs.</span>
          </h1>
          <p className="mt-6 max-w-md text-lg leading-relaxed text-muted-foreground">
            SchemaDrift parses your DDL, correlates schema evidence, and produces a
            reviewable, evidence-linked report — no guessing, no guessed confidence.
          </p>
          <div className="mt-9 flex flex-wrap items-center gap-3">
            <Link
              href="/analyses"
              className="group inline-flex h-11 items-center gap-2 rounded-md bg-primary px-5 text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90"
            >
              Open the console
              <ArrowRight aria-hidden className="size-4 transition-transform duration-200 group-hover:translate-x-0.5" />
            </Link>
            <a
              href="#how-it-works"
              className="inline-flex h-11 items-center rounded-md border border-border bg-card px-5 text-sm font-medium text-foreground transition-colors hover:border-border-strong hover:bg-accent"
            >
              How it works
            </a>
          </div>
          <dl className="mt-10 flex flex-wrap gap-x-8 gap-y-3 font-mono text-[11px] uppercase tracking-wider text-muted-foreground">
            <div className="flex items-center gap-2"><span aria-hidden className="size-1.5 rounded-full bg-success" />Tenant-isolated</div>
            <div className="flex items-center gap-2"><span aria-hidden className="size-1.5 rounded-full bg-success" />Append-only audit log</div>
            <div className="flex items-center gap-2"><span aria-hidden className="size-1.5 rounded-full bg-success" />No production write path</div>
          </dl>
        </div>

        <figure
          aria-label="Example analysis report excerpt"
          className="animate-reveal-late overflow-hidden rounded-xl border border-border-strong bg-card shadow-[var(--panel-shadow)]"
        >
          <div className="flex items-center gap-2 border-b border-border px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
            <Terminal aria-hidden className="size-3.5" />
            <span className="truncate">report · 9f3c…a41 — drop_column.sql</span>
            <span className="ml-auto rounded border border-warning/40 bg-warning/10 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-warning">
              High risk
            </span>
          </div>
          <div className="space-y-4 p-4 font-mono text-[12px] leading-relaxed">
            <div className="rounded-md border border-border bg-background/60 p-3">
              <p className="text-muted-foreground">-- migration under review</p>
              <p><span className="text-primary">ALTER TABLE</span> users <span className="text-primary">DROP COLUMN</span> email;</p>
            </div>
            <div className="flex items-start gap-3 rounded-md border border-warning/30 bg-warning/5 p-3">
              <span className="mt-0.5 rounded-sm bg-warning px-1.5 py-0.5 text-[10px] font-bold text-[#1a130a]">HIGH</span>
              <div>
                <p className="font-sans text-sm font-semibold text-foreground">DESTRUCTIVE_DROP_COLUMN · users.email</p>
                <p className="mt-1 font-sans text-xs leading-relaxed text-muted-foreground">
                  Column is referenced by 2 ORM models and 1 view. Reversal requires backup restore.
                  Evidence attached: source references ×3 · <span className="text-success">valid</span>.
                </p>
              </div>
            </div>
            <p className="px-1 text-[11px] text-muted-foreground">reviewer: you · approval required before any sandbox run</p>
          </div>
        </figure>
      </section>

      <section id="how-it-works" className="relative border-t border-border bg-background/80">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <h2 className="text-balance text-2xl font-semibold tracking-tight text-foreground">Three mechanisms, one verdict</h2>
          <p className="mt-2 max-w-xl text-muted-foreground">No single signal is trusted alone. Deterministic checks, correlated evidence, and a disposable rehearsal — then a human decides.</p>
          <ul className="mt-10 grid gap-4 sm:grid-cols-3">
            {capabilities.map((cap) => (
              <li
                key={cap.title}
                className="group rounded-xl border border-border bg-card p-5 transition-colors hover:border-border-strong"
              >
                <cap.icon aria-hidden className="size-5 text-primary transition-transform duration-200 group-hover:-translate-y-0.5" />
                <h3 className="mt-4 text-base font-semibold text-card-foreground">{cap.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{cap.body}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <footer className="relative border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-6 py-6 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <p>SchemaDrift — database change review, engineered for PostgreSQL.</p>
          <p className="font-mono">self-hosted · no data leaves your VPC</p>
        </div>
      </footer>
    </main>
  );
}
