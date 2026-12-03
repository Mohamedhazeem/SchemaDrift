// Server-only auth helpers for the BFF layer. Never import from client components.
// RS256 JWTs signed by the dev issuer (local dev) or verified against a configured
// public key. Production uses the same code path with OIDC_* env vars pointed at the
// real IdP's public key distribution (see docs/adr/0008-bff-auth-and-replay-defense.md).

import { createPrivateKey, createPublicKey, createSign, createVerify, timingSafeEqual } from "node:crypto";
import { cookies } from "next/headers";

import { SESSION_COOKIE } from "../session";

export const SESSION_MAX_AGE_SECONDS = 60 * 60 * 8; // 8h
export { SESSION_COOKIE };

const DEV_ISSUER = process.env.SCHEMADRIFT_DEV_ISSUER ?? "schemadrift-dev";
const DEV_AUDIENCE = process.env.SCHEMADRIFT_DEV_AUDIENCE ?? "schemadrift-api";

export interface SessionClaims {
  sub: string;
  email: string;
  tenantId: string;
  jti: string;
  iat: number;
  exp: number;
}

function b64url(input: Buffer | string): string {
  return Buffer.from(input).toString("base64url");
}

function b64urlJson(value: unknown): string {
  return Buffer.from(JSON.stringify(value)).toString("base64url");
}

function decodeB64urlJson<T>(segment: string): T | null {
  try {
    return JSON.parse(Buffer.from(segment, "base64url").toString("utf8")) as T;
  } catch {
    return null;
  }
}

function privateKeyFromEnv() {
  const b64 = process.env.DEV_JWT_PRIVATE_KEY_B64;
  if (!b64) throw new Error("DEV_JWT_PRIVATE_KEY_B64 is not configured");
  return createPrivateKey({ key: Buffer.from(b64, "base64"), format: "der", type: "pkcs8" });
}

function publicKeyFromEnv() {
  const b64 = process.env.DEV_JWT_PUBLIC_KEY_B64;
  if (!b64) throw new Error("DEV_JWT_PUBLIC_KEY_B64 is not configured");
  return createPublicKey({ key: Buffer.from(b64, "base64"), format: "der", type: "spki" });
}

function mintToken(input: { sub: string; email: string; tenantId: string; ttlSeconds: number }): string {
  const now = Math.floor(Date.now() / 1000);
  const header = b64urlJson({ alg: "RS256", typ: "JWT", kid: "dev-1" });
  const payload = b64urlJson({
    iss: DEV_ISSUER,
    aud: DEV_AUDIENCE,
    sub: input.sub,
    email: input.email,
    tenant_id: input.tenantId,
    jti: crypto.randomUUID(),
    iat: now,
    exp: now + input.ttlSeconds,
  });
  const signingInput = `${header}.${payload}`;
  const signer = createSign("RSA-SHA256");
  signer.update(signingInput);
  const signature = signer.sign(privateKeyFromEnv());
  return `${signingInput}.${b64url(signature)}`;
}

export function mintSessionToken(input: { sub: string; email: string; tenantId: string }): string {
  return mintToken({ ...input, ttlSeconds: SESSION_MAX_AGE_SECONDS });
}

// Short-lived, single-use token for one upstream API call. The API enforces
// single-use via its jti replay cache, so the BFF mints a fresh token per
// request instead of forwarding the long-lived session token.
export function mintAccessToken(session: SessionClaims): string {
  return mintToken({ sub: session.sub, email: session.email, tenantId: session.tenantId, ttlSeconds: 120 });
}

export function verifySessionToken(token: string): SessionClaims | null {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const [headerB64, payloadB64, signatureB64] = parts;
  const header = decodeB64urlJson<{ alg?: string }>(headerB64);
  if (!header || header.alg !== "RS256") return null;
  const verifier = createVerify("RSA-SHA256");
  verifier.update(`${headerB64}.${payloadB64}`);
  let ok = false;
  try {
    ok = verifier.verify(publicKeyFromEnv(), Buffer.from(signatureB64, "base64url"));
  } catch {
    return null;
  }
  if (!ok) return null;
  const claims = decodeB64urlJson<Record<string, unknown>>(payloadB64);
  if (!claims) return null;
  const now = Math.floor(Date.now() / 1000);
  if (
    claims.iss !== DEV_ISSUER ||
    claims.aud !== DEV_AUDIENCE ||
    typeof claims.sub !== "string" ||
    typeof claims.email !== "string" ||
    typeof claims.tenant_id !== "string" ||
    typeof claims.jti !== "string" ||
    typeof claims.exp !== "number" ||
    typeof claims.iat !== "number" ||
    claims.exp <= now ||
    claims.iat > now + 60
  ) {
    return null;
  }
  return {
    sub: claims.sub,
    email: claims.email,
    tenantId: claims.tenant_id,
    jti: claims.jti,
    iat: claims.iat,
    exp: claims.exp,
  };
}

export function sessionCookieOptions(maxAge: number = SESSION_MAX_AGE_SECONDS) {
  return {
    httpOnly: true,
    sameSite: "lax" as const,
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge,
  };
}

export async function getSession(): Promise<SessionClaims | null> {
  const store = await cookies();
  const token = store.get(SESSION_COOKIE)?.value;
  if (!token) return null;
  return verifySessionToken(token);
}

export function safeEqual(a: string, b: string): boolean {
  const aBuf = Buffer.from(a);
  const bBuf = Buffer.from(b);
  if (aBuf.length !== bBuf.length) {
    // still compare against self to keep timing roughly constant
    timingSafeEqual(aBuf, aBuf);
    return false;
  }
  return timingSafeEqual(aBuf, bBuf);
}
