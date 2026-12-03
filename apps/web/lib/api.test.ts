import { afterEach, describe, expect, it, vi } from "vitest";

import { createAnalysis, getAnalysis, listAnalyses } from "./api";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("listAnalyses", () => {
  it("fetches the same-origin proxy endpoint with pagination", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, {
        items: [
          {
            analysis_id: "11111111-1111-4111-8111-111111111111",
            status: "complete",
            project_id: "22222222-2222-4222-8222-222222222222",
            created_at: "2026-12-03T00:00:00Z",
            completed_at: "2026-12-03T00:00:05Z",
            error_code: null,
          },
        ],
        has_more: true,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const page = await listAnalyses({ limit: 10, offset: 20 });
    expect(fetchMock).toHaveBeenCalledWith("/api/analyses?limit=10&offset=20", expect.anything());
    expect(page.items).toHaveLength(1);
    expect(page.items[0]?.status).toBe("complete");
    expect(page.hasMore).toBe(true);
  });
});

describe("getAnalysis", () => {
  it("throws ApiError with the server error code", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse(404, { detail: { code: "NOT_FOUND" } })),
    );
    await expect(getAnalysis("abc")).rejects.toMatchObject({ status: 404, code: "NOT_FOUND" });
  });

  it("normalizes snake_case payloads", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(200, {
          analysis_id: "a1",
          tenant_id: "t1",
          project_id: "p1",
          status: "complete",
          created_at: "2026-12-03T00:00:00Z",
          completed_at: null,
          error_code: null,
          coverage: {},
          report: null,
        }),
      ),
    );
    const analysis = await getAnalysis("a1");
    expect(analysis.analysisId).toBe("a1");
    expect(analysis.report).toBeNull();
  });
});

describe("createAnalysis", () => {
  it("posts multipart form data to the BFF endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, {
        analysis_id: "a1",
        tenant_id: "t",
        project_id: "p",
        status: "complete",
        created_at: "2026-12-03T00:00:00Z",
        completed_at: null,
        error_code: null,
        coverage: {},
        report: null,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.append("project_id", "p");
    await createAnalysis(form);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/analyses");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
  });
});
