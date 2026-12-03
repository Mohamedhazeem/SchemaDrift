import { proxyToApi } from "@/lib/server/proxy";

export const dynamic = "force-dynamic";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const upstream = await proxyToApi(`/analyses/${encodeURIComponent(id)}/events`, request);
  const headers = new Headers(upstream.headers);
  headers.set("cache-control", "no-cache, no-transform");
  headers.set("x-accel-buffering", "no");
  return new Response(upstream.body, { status: upstream.status, headers });
}
