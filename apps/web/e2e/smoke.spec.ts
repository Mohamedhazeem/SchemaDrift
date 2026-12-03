import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const ENV_LOCAL = join(__dirname, "..", ".env.local");

function devEnv(): Record<string, string> {
  const raw = readFileSync(ENV_LOCAL, "utf8");
  const env: Record<string, string> = {};
  for (const line of raw.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const eq = trimmed.indexOf("=");
    env[trimmed.slice(0, eq)] = trimmed.slice(eq + 1);
  }
  return env;
}

const DEMO = {
  projectId: "00000000-0000-4000-8000-000000000003",
  profileId: "00000000-0000-4000-8000-000000000004",
  snapshotId: "00000000-0000-4000-8000-000000000005",
};

test.describe("SchemaDrift console", () => {
  test("unauthenticated visitors are redirected to /login", async ({ page }) => {
    await page.goto("/analyses");
    await expect(page).toHaveURL(/\/login\?next=%2Fanalyses/);
  });

  test("bad credentials show an inline error", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("dev@schemadrift.local");
    await page.getByLabel("Password").fill("definitely-wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText(/sign-in failed/i)).toBeVisible();
  });

  test("full flow: login, submit a migration, see the finding", async ({ page }) => {
    const env = devEnv();
    await page.goto("/login");
    await page.getByLabel("Email").fill(env.DEV_LOGIN_EMAIL);
    await page.getByLabel("Password").fill(env.DEV_LOGIN_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/analyses$/);

    await page.getByRole("link", { name: /new analysis/i }).first().click();
    await expect(page).toHaveURL(/\/analyses\/new$/);

    await page.locator('input[type="file"]').setInputFiles({
      name: `e2e-${randomUUID().slice(0, 8)}.sql`,
      mimeType: "application/sql",
      buffer: Buffer.from("ALTER TABLE users DROP COLUMN legacy_email;\n"),
    });
    await page.getByLabel("Project ID").fill(DEMO.projectId);
    await page.getByLabel(/Database profile ID/).fill(DEMO.profileId);
    await page.getByRole("button", { name: /analyze migration/i }).click();

    await expect(page).toHaveURL(/\/analyses\/[0-9a-f-]{36}$/, { timeout: 30_000 });
    await expect(page.getByText("DESTRUCTIVE_DROP_COLUMN").first()).toBeVisible({ timeout: 30_000 });
  });
});
