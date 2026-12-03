"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Loader2, LockKeyhole } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export function LoginForm({ next, devAuthEnabled }: { next: string; devAuthEnabled: boolean }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { error?: string } | null;
        setError(
          body?.error === "too_many_attempts"
            ? "Too many failed attempts. Wait a few minutes and try again."
            : "Sign-in failed. Check your credentials and try again.",
        );
        return;
      }
      const safeNext = next.startsWith("/") && !next.startsWith("//") ? next : "/analyses";
      router.replace(safeNext);
      router.refresh();
    } catch {
      setError("The server is unreachable. Is the API running?");
    } finally {
      setPending(false);
    }
  }

  return (
    <Card className="w-full max-w-sm border-border-strong bg-card shadow-[var(--panel-shadow)]">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-lg">
          <LockKeyhole aria-hidden className="size-4 text-primary" />
          Sign in to the console
        </CardTitle>
        <CardDescription>
          {devAuthEnabled
            ? "Development sign-in — use the credentials from your local .env."
            : "This environment expects single sign-on via your identity provider."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate={false}>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              autoFocus
              required
              spellCheck={false}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              spellCheck={false}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••"
            />
          </div>
          {error ? (
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              {error}
            </p>
          ) : null}
          <Button type="submit" disabled={pending || !devAuthEnabled} className="h-10 font-semibold">
            {pending ? (
              <>
                <Loader2 aria-hidden className="size-4 animate-spin" />
                Signing in…
              </>
            ) : (
              "Sign in"
            )}
          </Button>
          {!devAuthEnabled ? (
            <p className="text-center text-xs text-muted-foreground">
              Dev login is disabled. Set <code className="font-mono">DEV_AUTH_ENABLED=1</code> in the web environment, or configure OIDC for production.
            </p>
          ) : null}
        </form>
      </CardContent>
    </Card>
  );
}
