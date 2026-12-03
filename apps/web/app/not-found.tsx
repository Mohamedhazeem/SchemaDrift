import Link from "next/link";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-background px-6 text-center">
      <p className="font-mono text-[11px] uppercase tracking-[0.25em] text-primary">404</p>
      <h1 className="text-2xl font-semibold text-foreground">Nothing here</h1>
      <p className="max-w-md text-sm text-muted-foreground">
        The page you asked for does not exist. It may have been moved, or the link is wrong.
      </p>
      <Link href="/analyses" className="mt-2 inline-flex h-10 items-center rounded-md border border-border-strong bg-secondary px-4 text-sm font-medium text-foreground transition-colors hover:border-primary/60 hover:text-primary">
        Back to analyses
      </Link>
    </main>
  );
}
