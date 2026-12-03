import { proxyToApi } from "@/lib/server/proxy";

export const dynamic = "force-dynamic";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToApi(`/analyses/${encodeURIComponent(id)}`, request, { timeoutMs: 15_000 });
}
