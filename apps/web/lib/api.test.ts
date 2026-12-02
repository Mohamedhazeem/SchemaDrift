import { describe, expect, it } from "vitest";

import { apiUrl } from "./api";

describe("apiUrl", () => {
  it("builds an absolute API URL from the configured base", () => {
    expect(apiUrl("/health/live")).toBe("http://localhost:8000/health/live");
  });
});