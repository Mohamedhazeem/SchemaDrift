"use client";

import { useRef, useState, type FormEvent } from "react";

import { createAnalysis } from "../../lib/api";
import type { AnalysisResponse } from "./types";

export const MAX_MIGRATION_BYTES = 1_048_576;

export type CreateAnalysisFn = (form: FormData) => Promise<AnalysisResponse>;

export type ValidationCode =
  | "file_required"
  | "file_too_large"
  | "file_type"
  | "field_required";

export type ValidationResult = { ok: true } | { ok: false; code: ValidationCode; message: string };

export class SubmitValidationError extends Error {
  readonly code: ValidationCode;
  readonly field: string;

  constructor(code: ValidationCode, field: string, message: string) {
    super(message);
    this.name = "SubmitValidationError";
    this.code = code;
    this.field = field;
  }
}

export interface SubmitInput {
  file: File | null;
  projectId: string;
  profileId: string;
  snapshotId: string;
}

function isTextFile(file: File): boolean {
  if (file.type === "" || file.type === "application/sql" || file.type.startsWith("text/")) {
    return true;
  }
  return file.name.toLowerCase().endsWith(".sql");
}

export function validateMigrationFile(file: File | null): ValidationResult {
  if (!file) {
    return { ok: false, code: "file_required", message: "Choose a migration file." };
  }
  if (file.size === 0) {
    return { ok: false, code: "file_required", message: "The migration file is empty." };
  }
  if (file.size > MAX_MIGRATION_BYTES) {
    return {
      ok: false,
      code: "file_too_large",
      message: "The migration file exceeds the 1 MiB limit.",
    };
  }
  if (!isTextFile(file)) {
    return {
      ok: false,
      code: "file_type",
      message: "The migration must be a text SQL file.",
    };
  }
  return { ok: true };
}

export function buildAnalysisForm(input: SubmitInput): FormData {
  const form = new FormData();
  if (input.file) {
    form.append("migration", input.file);
  }
  form.append("project_id", input.projectId);
  form.append("database_profile_id", input.profileId);
  if (input.snapshotId.trim() !== "") {
    form.append("repository_snapshot_id", input.snapshotId);
  }
  return form;
}

export async function submitAnalysis(
  input: SubmitInput,
  createAnalysisFn: CreateAnalysisFn = createAnalysis,
): Promise<AnalysisResponse> {
  const fileResult = validateMigrationFile(input.file);
  if (!fileResult.ok) {
    throw new SubmitValidationError(fileResult.code, "migration", fileResult.message);
  }
  if (input.projectId.trim() === "") {
    throw new SubmitValidationError("field_required", "project", "Choose a project.");
  }
  if (input.profileId.trim() === "") {
    throw new SubmitValidationError(
      "field_required",
      "profile",
      "Choose a database profile.",
    );
  }
  return createAnalysisFn(buildAnalysisForm(input));
}

export interface SubmitFormProps {
  onCreated?: (analysis: AnalysisResponse) => void;
}

export function SubmitForm({ onCreated }: SubmitFormProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [projectId, setProjectId] = useState("");
  const [profileId, setProfileId] = useState("");
  const [snapshotId, setSnapshotId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<{ field: string; message: string } | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      const analysis = await submitAnalysis({
        file: fileRef.current?.files?.[0] ?? null,
        projectId,
        profileId,
        snapshotId,
      });
      onCreated?.(analysis);
    } catch (caught) {
      if (caught instanceof SubmitValidationError) {
        setError({ field: caught.field, message: caught.message });
      } else {
        setError({ field: "form", message: "The analysis could not be started." });
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <div>
        <label htmlFor="migration">Migration file</label>
        <input
          ref={fileRef}
          id="migration"
          name="migration"
          type="file"
          accept=".sql,text/x-sql,application/sql"
          aria-describedby={error?.field === "migration" ? "migration-error" : undefined}
        />
        {error?.field === "migration" ? (
          <p id="migration-error" role="alert">
            {error.message}
          </p>
        ) : null}
      </div>
      <div>
        <label htmlFor="project">Project</label>
        <input
          id="project"
          name="project"
          value={projectId}
          onChange={(event) => setProjectId(event.target.value)}
          aria-describedby={error?.field === "project" ? "project-error" : undefined}
        />
        {error?.field === "project" ? (
          <p id="project-error" role="alert">
            {error.message}
          </p>
        ) : null}
      </div>
      <div>
        <label htmlFor="profile">Database profile</label>
        <input
          id="profile"
          name="profile"
          value={profileId}
          onChange={(event) => setProfileId(event.target.value)}
          aria-describedby={error?.field === "profile" ? "profile-error" : undefined}
        />
        {error?.field === "profile" ? (
          <p id="profile-error" role="alert">
            {error.message}
          </p>
        ) : null}
      </div>
      <div>
        <label htmlFor="snapshot">Repository snapshot (optional)</label>
        <input
          id="snapshot"
          name="snapshot"
          value={snapshotId}
          onChange={(event) => setSnapshotId(event.target.value)}
        />
      </div>
      {error && error.field === "form" ? (
        <p role="alert">{error.message}</p>
      ) : null}
      <button type="submit" disabled={pending}>
        {pending ? "Analyzing…" : "Start analysis"}
      </button>
    </form>
  );
}