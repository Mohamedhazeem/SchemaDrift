import { proxyToApi, assertSameOrigin } from "@/lib/server/proxy";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const { search } = new URL(request.url);
  return proxyToApi(`/analyses${search}`, request, { timeoutMs: 15_000 });
}

export async function POST(request: Request) {
  const originError = assertSameOrigin(request);
  if (originError) return originError;
  return proxyToApi("/analyses", request, { timeoutMs: 120_000 });
}
