"""Security hardening middleware (T081): response headers, origin (CSRF) guard, and cookie flags.

The API authenticates with bearer tokens, which browsers never attach automatically,
so classic cookie-based CSRF does not apply to authenticated requests. As defense in
depth, state-changing requests carrying a disallowed ``Origin`` header are rejected,
every response carries hardened headers, and any ``Set-Cookie`` that lacks
``Secure``/``HttpOnly``/``SameSite`` is upgraded in flight.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_CSP = "default-src 'none'; frame-ancestors 'none'"
_HSTS = "max-age=63072000; includeSubDomains"
_DEFAULT_HEADERS: Mapping[bytes, bytes] = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
    b"content-security-policy": _CSP.encode(),
    b"cross-origin-resource-policy": b"same-origin",
}


def _env_allowed_origins() -> frozenset[str]:
    raw = os.environ.get("SCHEMADRIFT_ALLOWED_ORIGINS", "")
    return frozenset(origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip())


def _harden_cookie(value: str) -> str:
    lowered = value.lower()
    hardened = value
    if "secure" not in lowered:
        hardened += "; Secure"
    if "httponly" not in lowered:
        hardened += "; HttpOnly"
    if "samesite=" not in lowered:
        hardened += "; SameSite=strict"
    return hardened


def _harden_start(message: Message, *, scheme: str) -> Message:
    raw = [list(pair) for pair in message.get("headers", [])]
    seen = {pair[0].lower() for pair in raw}
    for key, value in _DEFAULT_HEADERS.items():
        if key not in seen:
            raw.append([key, value])
    if scheme == "https" and b"strict-transport-security" not in seen:
        raw.append([b"strict-transport-security", _HSTS.encode()])
    cookies = [pair for pair in raw if pair[0].lower() == b"set-cookie"]
    if cookies:
        raw = [pair for pair in raw if pair[0].lower() != b"set-cookie"]
        for _, value in cookies:
            hardened = _harden_cookie(value.decode("latin-1")).encode("latin-1")
            raw.append([b"set-cookie", hardened])
    message["headers"] = [(key, value) for key, value in raw]
    return message


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, allowed_origins: frozenset[str] | None = None) -> None:
        self.app = app
        self._allowed_origins = allowed_origins

    def _allowed(self) -> frozenset[str]:
        if self._allowed_origins is not None:
            return self._allowed_origins
        return _env_allowed_origins()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "GET").upper()
        headers = {key.lower(): value for key, value in scope.get("headers", ())}
        origin = headers.get(b"origin", b"").decode("latin-1").strip().rstrip("/")
        if method not in _SAFE_METHODS and origin and origin not in self._allowed():
            response = JSONResponse({"detail": {"code": "ORIGIN_NOT_ALLOWED"}}, status_code=403)
            await response(scope, receive, send)
            return
        scheme = scope.get("scheme", "http")

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = _harden_start(message, scheme=scheme)
            await send(message)

        await self.app(scope, receive, send_wrapper)


__all__ = ["SecurityHeadersMiddleware", "_harden_cookie"]
