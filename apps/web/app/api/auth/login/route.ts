import { NextResponse } from "next/server";
import { loginThrottleKey, isLoginThrottled, recordLoginFailure, clearLoginFailures } from "@/lib/server/rate-limit";
import { mintSessionToken, safeEqual, SESSION_COOKIE, sessionCookieOptions } from "@/lib/server/auth";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  if (process.env.DEV_AUTH_ENABLED !== "1") {
    return NextResponse.json({ error: "dev_login_disabled" }, { status: 403 });
  }
  let body: { email?: unknown; password?: unknown };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "invalid_request" }, { status: 400 });
  }
  const email = typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  const password = typeof body.password === "string" ? body.password : "";
  if (!email || !password) {
    return NextResponse.json({ error: "invalid_request" }, { status: 400 });
  }

  const forwardedFor = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ?? "local";
  const throttleKey = loginThrottleKey(forwardedFor, email);
  if (isLoginThrottled(throttleKey)) {
    return NextResponse.json({ error: "too_many_attempts" }, { status: 429 });
  }

  const expectedEmail = (process.env.DEV_LOGIN_EMAIL ?? "").toLowerCase();
  const expectedPassword = process.env.DEV_LOGIN_PASSWORD ?? "";
  const tenantId = process.env.DEV_TENANT_ID ?? "";
  const ok =
    expectedEmail.length > 0 &&
    tenantId.length > 0 &&
    safeEqual(email, expectedEmail) &&
    safeEqual(password, expectedPassword);
  if (!ok) {
    recordLoginFailure(throttleKey);
    return NextResponse.json({ error: "invalid_credentials" }, { status: 401 });
  }
  clearLoginFailures(throttleKey);

  const subject = process.env.DEV_USER_ID ?? "00000000-0000-4000-8000-000000000002";
  const token = mintSessionToken({ sub: subject, email, tenantId });
  const response = NextResponse.json({ email });
  response.cookies.set(SESSION_COOKIE, token, sessionCookieOptions());
  return response;
}
