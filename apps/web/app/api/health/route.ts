// Public health passthrough so the browser can check API+DB status without CORS.
export const dynamic = "force-dynamic";

export async function GET() {
  const base = (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/$/, "");
  try {
    const upstream = await fetch(`${base}/health/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    const body = (await upstream.json()) as unknown;
    return Response.json(body, { status: upstream.status });
  } catch {
    return Response.json({ status: "unavailable", database_configured: false }, { status: 503 });
  }
}
