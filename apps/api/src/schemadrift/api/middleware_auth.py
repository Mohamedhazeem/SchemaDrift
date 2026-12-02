"""OIDC authentication middleware (T019).

Validates the bearer token's signature (via JWKS), issuer, audience, expiry and
subject, and binds a server-side nonce. The tenant is never trusted from the
client: it is resolved through ``app.resolve_active_membership(tenant_id, iss,
sub)`` and only an active membership yields an actor. Verified tenant/actor are
set on ``request.state`` for downstream handlers. All failures fail closed.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import jwt
from jwt import PyJWKClient
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

_ALLOWED_ALGORITHMS = ["RS256", "ES256"]
_DISCOVERY_SUFFIX = "/.well-known/openid-configuration"


class AuthError(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True, slots=True)
class VerifiedIdentity:
    issuer: str
    subject: str
    nonce: str | None


@dataclass(frozen=True, slots=True)
class Membership:
    user_id: str
    tenant_role: str


MembershipResolver = Callable[[str, str, str], Awaitable[Membership | None]]


@runtime_checkable
class NonceStore(Protocol):
    def consume(self, nonce: str) -> bool: ...


class InMemoryNonceStore:
    def __init__(self) -> None:
        self._nonces: set[str] = set()

    def register(self, nonce: str) -> None:
        self._nonces.add(nonce)

    def consume(self, nonce: str) -> bool:
        if nonce in self._nonces:
            self._nonces.discard(nonce)
            return True
        return False


def _discover_jwks_uri(issuer: str) -> str:
    url = issuer.rstrip("/") + _DISCOVERY_SUFFIX
    try:
        with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310  # nosec
            document = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, ValueError):
        raise AuthError(500, "auth_not_configured") from None
    jwks_uri = document.get("jwks_uri") if isinstance(document, dict) else None
    if not isinstance(jwks_uri, str) or not jwks_uri:
        raise AuthError(500, "auth_not_configured")
    return jwks_uri


class PyJwtVerifier:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        jwks_uri: str,
        algorithms: list[str] | None = None,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        self._algorithms = algorithms or list(_ALLOWED_ALGORITHMS)
        self._jwks = PyJWKClient(jwks_uri)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> PyJwtVerifier:
        source = os.environ if env is None else env
        issuer = source.get("OIDC_ISSUER", "")
        audience = source.get("OIDC_AUDIENCE", "")
        if not issuer or not audience:
            raise AuthError(500, "auth_not_configured")
        jwks_uri = source.get("OIDC_JWKS_URI", "") or _discover_jwks_uri(issuer)
        return cls(issuer=issuer, audience=audience, jwks_uri=jwks_uri)

    def verify(self, token: str) -> VerifiedIdentity:
        try:
            signing_key = self._jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=self._algorithms,
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub"], "verify_aud": True},
            )
        except jwt.PyJWTError:
            raise AuthError(401, "unauthorized") from None
        nonce = claims.get("nonce")
        return VerifiedIdentity(
            issuer=self._issuer,
            subject=str(claims["sub"]),
            nonce=str(nonce) if nonce else None,
        )


def _bearer_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError(401, "unauthorized")
    return token.strip()


class AuthMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        verifier: PyJwtVerifier,
        membership_resolver: MembershipResolver,
        nonce_store: NonceStore,
        tenant_header: str = "x-tenant-id",
        public_paths: tuple[str, ...] = ("/health/live", "/health/ready"),
    ) -> None:
        super().__init__(app)
        self._verifier = verifier
        self._membership_resolver = membership_resolver
        self._nonce_store = nonce_store
        self._tenant_header = tenant_header
        self._public_paths = frozenset(public_paths)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "OPTIONS" or request.url.path in self._public_paths:
            return await call_next(request)
        try:
            identity = self._verifier.verify(_bearer_token(request))
            if not identity.nonce or not self._nonce_store.consume(identity.nonce):
                raise AuthError(401, "unauthorized")
            tenant_id = request.headers.get(self._tenant_header, "").strip()
            if not tenant_id:
                raise AuthError(401, "unauthorized")
            membership = await self._membership_resolver(
                tenant_id, identity.issuer, identity.subject
            )
            if membership is None:
                raise AuthError(403, "forbidden")
        except AuthError as exc:
            return JSONResponse({"error": exc.code}, status_code=exc.status_code)
        _set_state(
            request,
            tenant_id=tenant_id,
            actor_id=membership.user_id,
            tenant_role=membership.tenant_role,
            verified_iss=identity.issuer,
            verified_sub=identity.subject,
        )
        return await call_next(request)


def _set_state(request: Request, **values: object) -> None:
    for name, value in values.items():
        setattr(request.state, name, value)


def _require(request: Request, attribute: str) -> str:
    value = getattr(request.state, attribute, None)
    if not value:
        raise AuthError(401, "unauthorized")
    return str(value)


def get_tenant_id(request: Request) -> str:
    return _require(request, "tenant_id")


def get_actor_id(request: Request) -> str:
    return _require(request, "actor_id")


def get_tenant_role(request: Request) -> str:
    return _require(request, "tenant_role")


def get_verified_issuer(request: Request) -> str:
    return _require(request, "verified_iss")


def get_verified_subject(request: Request) -> str:
    return _require(request, "verified_sub")
