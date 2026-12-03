// Server-side proxy from the browser to the FastAPI service.
// Attaches the session Bearer token, forwards the body stream untouched,
// enforces same-origin on mutations, and normalizes failures.

import { cookies } from "next/headers";
import { SESSION_COOKIE, mintAccessToken, verifySessionToken, type SessionClaims } from "./auth";

const API_BASE = (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/$/, "");

export interface Session {
  token: string;
  claims: SessionClaims;
}

export async function requireSession(): Promise<Session | null> {
  const store = await cookies();
  const token = store.get(SESSION_COOKIE)?.value;
  if (!token) return null;
  const claims = verifySessionToken(token);
  if (!claims) return null;
  return { token, claims };
}

export function assertSameOrigin(request: Request): Response | null {
  const method = request.method.toUpperCase();
  if (method === "GET" || method === "HEAD" || method === "OPTIONS") return null;
  const origin = request.headers.get("origin");
  if (!origin) return null; // curl/non-browser clients: cookie auth still enforced by FastAPI as well
  try {
    if (new URL(origin).origin !== new URL(request.url).origin) {
      return Response.json({ error: "origin_not_allowed" }, { status: 403 });
    }
  } catch {
    return Response.json({ error: "origin_not_allowed" }, { status: 403 });
  }
  return null;
}

const HOP_BY_HOP = new Set([
  "host",
  "connection",
  "content-length",
  "transfer-encoding",
  "keep-alive",
  "upgrade",
  "te",
  "trailer",
  "proxy-authorization",
]);

export async function proxyToApi(
  path: string,
  request: Request,
  options: { timeoutMs?: number } = {},
): Promise<Response> {
  const session = await requireSession();
  if (!session) {
    return Response.json({ error: "unauthorized" }, { status: 401 });
  }

  const url = `${API_BASE}${path}`;
  const headers = new Headers();
  headers.set("authorization", `Bearer ${mintAccessToken(session.claims)}`);
  headers.set("x-tenant-id", session.claims.tenantId);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  headers.set("accept", request.headers.get("accept") ?? "application/json");

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
    body: hasBody ? request.body : undefined,
    duplex: hasBody ? "half" : undefined,
    cache: "no-store",
  };
  if (options.timeoutMs && options.timeoutMs > 0) {
    init.signal = AbortSignal.timeout(options.timeoutMs);
  }

  let upstream: Response;
  try {
    upstream = await fetch(url, init);
  } catch {
    return Response.json({ error: "upstream_unavailable" }, { status: 502 });
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) responseHeaders.set(key, value);
  });
  responseHeaders.delete("set-cookie");

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}
