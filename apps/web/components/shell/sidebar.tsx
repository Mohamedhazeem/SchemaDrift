"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { LayoutList, LogOut, Menu, PlusCircle, ShieldCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/analyses", label: "Analyses", icon: LayoutList },
  { href: "/analyses/new", label: "New analysis", icon: PlusCircle },
] as const;

function Logo() {
  return (
    <Link href="/analyses" className="flex items-center gap-2.5 rounded-md px-2 py-2" aria-label="SchemaDrift analyses">
      <svg width="26" height="26" viewBox="0 0 32 32" role="img" aria-hidden="true">
        <rect width="32" height="32" rx="7" fill="#161b26" stroke="#2b3446" />
        <path d="M8 23V9h4.6c3.9 0 6.4 2.6 6.4 7s-2.5 7-6.4 7H8z" fill="none" stroke="#F5B04C" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
        <path d="M15.5 19.5 24 25m-8.5-11L24 7" stroke="#F5B04C" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className="font-mono text-[15px] font-medium tracking-tight text-foreground">schemadrift</span>
    </Link>
  );
}

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Primary" className="flex flex-col gap-1 px-3">
      {NAV.map((item) => {
        const active = pathname === item.href || (item.href !== "/analyses" && pathname.startsWith(item.href));
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground",
              active && "bg-accent text-foreground shadow-[inset_2px_0_0_#f5b04c]",
            )}
          >
            <Icon aria-hidden className="size-4 shrink-0" />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function Sidebar({ user, environment }: { user: { email: string }; environment: string }) {
  const [open, setOpen] = useState(false);
  const router = useRouter();

  async function signOut() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.replace("/login");
    router.refresh();
  }

  const footer = (
    <div className="border-t border-border p-3">
      <div className="mb-2 flex items-center gap-2 px-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
        <ShieldCheck aria-hidden className="size-3.5 text-success" />
        <span>{environment}</span>
      </div>
      <p className="truncate px-2 text-xs text-muted-foreground" title={user.email}>
        {user.email}
      </p>
      <button
        type="button"
        onClick={signOut}
        className="mt-2 flex h-9 w-full items-center gap-2 rounded-md px-2 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
      >
        <LogOut aria-hidden className="size-4" />
        Sign out
      </button>
    </div>
  );

  return (
    <>
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-border bg-card/40 lg:flex">
        <div className="flex h-14 items-center border-b border-border px-3">
          <Logo />
        </div>
        <div className="flex-1 overflow-y-auto py-4">
          <NavItems />
        </div>
        {footer}
      </aside>

      <div className="flex h-14 items-center justify-between border-b border-border px-4 lg:hidden">
        <Logo />
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Open navigation"
          className="flex size-10 items-center justify-center rounded-md border border-border text-foreground"
        >
          <Menu aria-hidden className="size-5" />
        </button>
      </div>

      {open ? (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button aria-label="Close navigation" className="absolute inset-0 h-full w-full bg-black/60" onClick={() => setOpen(false)} />
          <div className="absolute left-0 top-0 flex h-full w-72 flex-col border-r border-border bg-[#0e121b]">
            <div className="flex h-14 items-center justify-between border-b border-border px-3">
              <Logo />
              <Button variant="ghost" size="icon" onClick={() => setOpen(false)} aria-label="Close navigation">
                <X aria-hidden />
              </Button>
            </div>
            <div className="flex-1 overflow-y-auto py-4">
              <NavItems onNavigate={() => setOpen(false)} />
            </div>
            {footer}
          </div>
        </div>
      ) : null}
    </>
  );
}
