import { NextResponse } from "next/server";
import { requireSession } from "@/lib/server/proxy";

export const dynamic = "force-dynamic";

export async function GET() {
  const session = await requireSession();
  if (!session) {
    return NextResponse.json({ authenticated: false }, { status: 401 });
  }
  return NextResponse.json({
    authenticated: true,
    email: session.claims.email,
    tenantId: session.claims.tenantId,
    expiresAt: new Date(session.claims.exp * 1000).toISOString(),
  });
}
