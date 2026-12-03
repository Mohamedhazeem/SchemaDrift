// Next 16 "proxy" (formerly middleware). Runs on the Node runtime before routes.
// Only checks for the presence of the session cookie and redirects to /login;
// the real verification happens server-side in every route handler and RSC.
import { NextResponse, type NextRequest } from "next/server";
import { SESSION_COOKIE } from "@/lib/session";

export function proxy(request: NextRequest) {
  const session = request.cookies.get(SESSION_COOKIE);
  if (!session?.value) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.searchParams.set("next", request.nextUrl.pathname);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/analyses/:path*"],
};
