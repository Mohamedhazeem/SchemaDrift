"""Auth composition root: builds the token verifier and membership resolver
for the selected auth mode.

Modes (SCHEMADRIFT_AUTH_MODE):
  oidc (default) — RS256/ES256 via JWKS (OIDC_ISSUER/AUDIENCE/JWKS_URI), for
                   real identity providers. Production path; mounts middleware.
  dev            — RS256 verified with the local development keypair
                   (DEV_AUTH_PUBLIC_KEY_B64). For local development only; the
                   matching private key stays inside the BFF layer. Never set
                   this in production.
  disabled       — no auth middleware mounted. Tests only; never for serving traffic.

The membership resolver always reads the database (app.resolve_active_membership),
so the dev loop exercises the same authorization path as production.
"""

from __future__ import annotations

import base64
import logging
import os
from collections.abc import Mapping
from typing import Any
from uuid import UUID

import jwt
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from schemadrift.api.middleware_auth import (
    AuthError,
    Membership,
    MembershipResolver,
    PyJwtVerifier,
    TokenVerifier,
    VerifiedIdentity,
)

_DEFAULT_ISSUER = "schemadrift-dev"
_DEFAULT_AUDIENCE = "schemadrift-api"


class DevTokenVerifier:
    """Verifies RS256 tokens minted by the local BFF (see scripts/dev_auth_keys.py)."""

    def __init__(self, *, public_key_b64: str, issuer: str, audience: str) -> None:
        try:
            key_bytes = base64.b64decode(public_key_b64, validate=True)
        except Exception as exc:
            raise AuthError(500, "auth_not_configured") from exc
        try:
            from cryptography.hazmat.primitives.serialization import load_der_public_key

            self._key: Any = load_der_public_key(key_bytes)
        except Exception as exc:
            raise AuthError(500, "auth_not_configured") from exc
        self._issuer = issuer
        self._audience = audience

    def verify(self, token: str) -> VerifiedIdentity:
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub", "jti"], "verify_aud": True},
            )
        except jwt.PyJWTError:
            raise AuthError(401, "unauthorized") from None
        return VerifiedIdentity(
            issuer=self._issuer,
            subject=str(claims["sub"]),
            jti=str(claims["jti"]),
            expires_at=float(claims["exp"]),
        )


class PostgresMembershipResolver:
    """Resolves active tenant memberships via app.resolve_active_membership()."""

    def __init__(self, database_url: str, *, min_size: int = 1, max_size: int = 4) -> None:
        self._pool = ConnectionPool(
            database_url,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row, "autocommit": True},
        )

    async def __call__(self, tenant_id: str, issuer: str, subject: str) -> Membership | None:
        try:
            tenant_uuid = UUID(tenant_id)
        except ValueError:
            return None

        def _query() -> Membership | None:
            with self._pool.connection() as conn:
                row: Any = conn.execute(
                    "SELECT user_id, tenant_role FROM app.resolve_active_membership(%s, %s, %s)",
                    (tenant_uuid, issuer, subject),
                ).fetchone()
            if row is None:
                return None
            return Membership(user_id=str(row["user_id"]), tenant_role=str(row["tenant_role"]))

        import asyncio

        return await asyncio.to_thread(_query)

    def close(self) -> None:
        self._pool.close()


class PostgresReplayCache:
    """Shared, cross-replica JWT id replay cache backed by app.replay_jti (W09).

    First use of a ``jti`` wins; replays are rejected. Because the table is shared,
    every API replica enforces single-use tokens (the node-local cache only protects
    one process). Expired rows are purged opportunistically on write. ``pool`` is
    injectable for tests.
    """

    def __init__(
        self,
        database_url: str | None = None,
        *,
        pool: Any | None = None,
        min_size: int = 1,
        max_size: int = 4,
    ) -> None:
        self._pool = pool or ConnectionPool(
            database_url or "",
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row, "autocommit": True},
        )

    def check_and_record(self, jti: str, expires_at: float) -> bool:
        with self._pool.connection() as conn:
            conn.execute("DELETE FROM app.replay_jti WHERE expires_at <= now()")
            cursor = conn.execute(
                "INSERT INTO app.replay_jti (jti, expires_at)"
                " VALUES (%s, to_timestamp(%s)) ON CONFLICT (jti) DO NOTHING",
                (jti, expires_at),
            )
            return bool(cursor.rowcount and cursor.rowcount > 0)

    def close(self) -> None:
        self._pool.close()


class DenyAllVerifier:
    """Fail-closed stand-in used when auth is misconfigured: rejects everything."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def verify(self, token: str) -> VerifiedIdentity:
        raise AuthError(503, "auth_not_configured")


def _deny_all(reason: str) -> DenyAllVerifier:
    logging.getLogger(__name__).error("auth disabled: %s", reason)
    return DenyAllVerifier(reason)


class DenyAllMembershipResolver:
    """Fail-closed resolver used when no database is configured."""

    async def __call__(self, tenant_id: str, issuer: str, subject: str) -> Membership | None:
        return None


def build_auth(
    env: Mapping[str, str] | None = None,
) -> tuple[TokenVerifier | None, MembershipResolver]:
    source = os.environ if env is None else env
    mode = source.get("SCHEMADRIFT_AUTH_MODE", "oidc").strip().lower()
    database_url = source.get("DATABASE_URL", "").strip()
    resolver: MembershipResolver = (
        PostgresMembershipResolver(database_url) if database_url else DenyAllMembershipResolver()
    )

    if mode == "disabled":
        return None, resolver
    if mode == "dev":
        public_key = source.get("DEV_AUTH_PUBLIC_KEY_B64", "").strip()
        if not public_key:
            return _deny_all("DEV_AUTH_PUBLIC_KEY_B64 is not configured"), resolver
        verifier: TokenVerifier = DevTokenVerifier(
            public_key_b64=public_key,
            issuer=source.get("DEV_AUTH_ISSUER", _DEFAULT_ISSUER),
            audience=source.get("DEV_AUTH_AUDIENCE", _DEFAULT_AUDIENCE),
        )
        return verifier, resolver
    try:
        return PyJwtVerifier.from_env(source), resolver
    except AuthError:
        return _deny_all("OIDC verifier is not configured (SCHEMADRIFT_AUTH_MODE=oidc)"), resolver


__all__ = [
    "DevTokenVerifier",
    "PostgresMembershipResolver",
    "PostgresReplayCache",
    "DenyAllMembershipResolver",
    "build_auth",
]
