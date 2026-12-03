"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent, type DragEvent } from "react";
import { FileCode2, Loader2, UploadCloud, X } from "lucide-react";
import { toast } from "sonner";

import { createAnalysis } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";

const MAX_BYTES = 1_048_576;
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const DEMO_PROJECT_ID = "00000000-0000-4000-8000-000000000003";
export const DEMO_PROFILE_ID = "00000000-0000-4000-8000-000000000004";
export const DEMO_SNAPSHOT_ID = "00000000-0000-4000-8000-000000000005";

const ERROR_MESSAGES: Record<string, string> = {
  VALIDATION_ERROR: "The upload was rejected: file too large, unreadable, or not a UTF-8 SQL file.",
  NOT_FOUND: "That project or database profile was not found for your tenant. Check the IDs.",
  UNAUTHORIZED: "Your session expired. Sign in again.",
  RATE_LIMITED: "Too many requests. Wait a moment and retry.",
};

export function SubmitAnalysisForm() {
  const router = useRouter();
  const fileInputId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [projectId, setProjectId] = useState("");
  const [profileId, setProfileId] = useState("");
  const [snapshotId, setSnapshotId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const dropRef = useRef<HTMLDivElement>(null);

  const idsValid = UUID_PATTERN.test(projectId.trim()) && UUID_PATTERN.test(profileId.trim());
  const snapshotValid = snapshotId.trim() === "" || UUID_PATTERN.test(snapshotId.trim());
  const canSubmit = file !== null && idsValid && snapshotValid && !submitting;

  useEffect(() => {
    if (!error) return;
    document.getElementById("analysis-form-error")?.focus();
  }, [error]);

  function pickFile(candidate: File | null) {
    setError(null);
    if (!candidate) return;
    if (candidate.size > MAX_BYTES) {
      setError("That file is larger than 1 MiB. Split the migration or trim it down.");
      return;
    }
    if (candidate.size === 0) {
      setError("That file is empty.");
      return;
    }
    setFile(candidate);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragOver(false);
    pickFile(event.dataTransfer.files?.[0] ?? null);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || !canSubmit) return;
    setError(null);
    setSubmitting(true);
    try {
      const form = new FormData();
      form.append("migration", file, file.name);
      form.append("project_id", projectId.trim());
      form.append("database_profile_id", profileId.trim());
      if (snapshotId.trim()) form.append("repository_snapshot_id", snapshotId.trim());
      const created = await createAnalysis(form);
      toast.success("Migration submitted for analysis");
      router.push(`/analyses/${created.analysisId}`);
    } catch (cause) {
      if (cause instanceof ApiError) {
        setError(ERROR_MESSAGES[cause.code] ?? `Request failed (${cause.code}).`);
      } else {
        setError("The server is unreachable. Is the API running on port 8000?");
      }
      setSubmitting(false);
    }
  }

  const fieldClass =
    "h-10 border-border bg-background font-mono text-[13px] text-foreground placeholder:text-muted-foreground focus-visible:ring-ring";

  return (
    <form onSubmit={onSubmit} className="grid gap-6 lg:grid-cols-5" noValidate={false}>
      <div className="flex flex-col gap-5 lg:col-span-3">
        <div
          ref={dropRef}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={onDrop}
          className={cn(
            "flex min-h-56 flex-col items-center justify-center rounded-xl border border-dashed px-6 py-10 text-center transition-colors",
            dragOver ? "border-primary bg-primary/5" : "border-border-strong bg-card",
          )}
        >
          {file ? (
            <div className="flex max-w-full flex-col items-center gap-3">
              <FileCode2 aria-hidden className="size-10 text-primary" />
              <div>
                <p className="max-w-xs truncate font-mono text-sm text-foreground" title={file.name}>{file.name}</p>
                <p className="mt-0.5 font-mono text-[11px] text-muted-foreground">{(file.size / 1024).toFixed(1)} KiB · ready to analyze</p>
              </div>
              <Button type="button" variant="ghost" size="sm" onClick={() => setFile(null)}>
                <X aria-hidden /> Remove file
              </Button>
            </div>
          ) : (
            <>
              <UploadCloud aria-hidden className="size-10 text-muted-foreground" />
              <p className="mt-3 text-sm font-medium text-foreground">Drop your migration here</p>
              <p className="mt-1 text-xs text-muted-foreground">Plain SQL, UTF-8, up to 1 MiB</p>
              <label htmlFor={fileInputId} className="mt-4 inline-flex h-9 cursor-pointer items-center rounded-md border border-border-strong bg-secondary px-4 text-sm font-medium text-foreground transition-colors hover:border-primary/60 hover:text-primary">
                Browse files
              </label>
              <input
                id={fileInputId}
                name="migration"
                type="file"
                accept=".sql,text/plain,application/sql"
                className="sr-only"
                onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
              />
            </>
          )}
        </div>

        {error ? (
          <p
            id="analysis-form-error"
            role="alert"
            tabIndex={-1}
            className="rounded-md border border-destructive/40 bg-destructive/10 px-4 py-2.5 text-sm text-destructive"
          >
            {error}
          </p>
        ) : null}
      </div>

      <fieldset className="flex flex-col gap-4 rounded-xl border border-border bg-card p-5 lg:col-span-2">
        <legend className="px-1 font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">
          Target
        </legend>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="project-id">Project ID</Label>
            <button type="button" onClick={() => setProjectId(DEMO_PROJECT_ID)} className="font-mono text-[11px] text-primary underline-offset-2 hover:underline">
              use demo project
            </button>
          </div>
          <Input id="project-id" name="project_id" required spellCheck={false} autoComplete="off" value={projectId} onChange={(e) => setProjectId(e.target.value)} placeholder="00000000-0000-4000-8000-…" className={fieldClass} aria-invalid={projectId !== "" && !UUID_PATTERN.test(projectId.trim())} />
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="profile-id">Database profile ID</Label>
            <button type="button" onClick={() => setProfileId(DEMO_PROFILE_ID)} className="font-mono text-[11px] text-primary underline-offset-2 hover:underline">
              use demo profile
            </button>
          </div>
          <Input id="profile-id" name="database_profile_id" required spellCheck={false} autoComplete="off" value={profileId} onChange={(e) => setProfileId(e.target.value)} placeholder="00000000-0000-4000-8000-…" className={fieldClass} aria-invalid={profileId !== "" && !UUID_PATTERN.test(profileId.trim())} />
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="snapshot-id">Repository snapshot <span className="text-muted-foreground">(optional)</span></Label>
            <button type="button" onClick={() => setSnapshotId(DEMO_SNAPSHOT_ID)} className="font-mono text-[11px] text-primary underline-offset-2 hover:underline">
              use demo snapshot
            </button>
          </div>
          <Input id="snapshot-id" name="repository_snapshot_id" spellCheck={false} autoComplete="off" value={snapshotId} onChange={(e) => setSnapshotId(e.target.value)} placeholder="00000000-0000-4000-8000-…" className={fieldClass} aria-invalid={!snapshotValid} />
        </div>

        <Button type="submit" disabled={!canSubmit} className="mt-1 h-11 font-semibold">
          {submitting ? (
            <>
              <Loader2 aria-hidden className="size-4 animate-spin" /> Analyzing…
            </>
          ) : (
            "Analyze migration"
          )}
        </Button>
        <p className="text-xs leading-relaxed text-muted-foreground">
          The migration is parsed and analyzed in an isolated, read-only sandbox. Nothing is executed against any database.
        </p>
      </fieldset>
    </form>
  );
}
