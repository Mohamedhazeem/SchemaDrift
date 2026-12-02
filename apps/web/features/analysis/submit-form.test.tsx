import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { AnalysisResponse } from "./types";
import {
  MAX_MIGRATION_BYTES,
  SubmitForm,
  SubmitValidationError,
  submitAnalysis,
  validateMigrationFile,
} from "./submit-form";

function sqlFile(content: string, name = "migration.sql", type = "text/x-sql"): File {
  return new File([content], name, { type });
}

const base: AnalysisResponse = {
  analysisId: "11111111-1111-4111-8111-111111111111",
  tenantId: "22222222-2222-4222-8222-222222222222",
  projectId: "33333333-3333-4333-8333-333333333333",
  status: "queued",
  createdAt: "2026-12-02T15:00:00Z",
  completedAt: null,
  errorCode: null,
  coverage: {},
  report: null,
};

describe("validateMigrationFile", () => {
  it("rejects a missing file", () => {
    const result = validateMigrationFile(null);
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.code).toBe("file_required");
    }
  });

  it("rejects an oversize file", () => {
    const big = new File([new Uint8Array(MAX_MIGRATION_BYTES + 1)], "big.sql", {
      type: "text/x-sql",
    });
    const result = validateMigrationFile(big);
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.code).toBe("file_too_large");
    }
  });

  it("rejects a non-text file type", () => {
    const result = validateMigrationFile(sqlFile("x", "dump.bin", "application/octet-stream"));
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.code).toBe("file_type");
    }
  });

  it("accepts a valid sql file", () => {
    expect(validateMigrationFile(sqlFile("select 1;")).ok).toBe(true);
  });
});

describe("submitAnalysis", () => {
  it("does not call createAnalysis when the file is oversize", async () => {
    const createAnalysis = vi.fn<(form: FormData) => Promise<AnalysisResponse>>(async () => base);
    const big = new File([new Uint8Array(MAX_MIGRATION_BYTES + 1)], "big.sql", {
      type: "text/x-sql",
    });
    await expect(
      submitAnalysis(
        { file: big, projectId: "proj", profileId: "prof", snapshotId: "" },
        createAnalysis,
      ),
    ).rejects.toBeInstanceOf(SubmitValidationError);
    expect(createAnalysis).not.toHaveBeenCalled();
  });

  it("calls createAnalysis with the migration and fields for a valid file", async () => {
    const createAnalysis = vi.fn<(form: FormData) => Promise<AnalysisResponse>>(async () => base);
    const file = sqlFile("select 1;");
    const result = await submitAnalysis(
      { file, projectId: "proj", profileId: "prof", snapshotId: "snap" },
      createAnalysis,
    );
    expect(createAnalysis).toHaveBeenCalledTimes(1);
    const form = createAnalysis.mock.calls[0][0];
    expect(form.get("migration")).toBe(file);
    expect(form.get("project_id")).toBe("proj");
    expect(form.get("database_profile_id")).toBe("prof");
    expect(form.get("repository_snapshot_id")).toBe("snap");
    expect(result).toBe(base);
  });
});

describe("SubmitForm", () => {
  it("renders accessible labels and a submit button", () => {
    const html = renderToStaticMarkup(createElement(SubmitForm));
    expect(html).toContain('for="migration"');
    expect(html).toContain('for="project"');
    expect(html).toContain('for="profile"');
    expect(html).toContain('type="submit"');
  });
});