import asyncio
import json
from unittest.mock import patch

import jwt
import pytest
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.types import Receive, Scope, Send

from schemadrift.api import middleware_auth
from schemadrift.api.middleware_auth import (
    AuthMiddleware,
    InMemoryReplayCache,
    Membership,
    MembershipResolver,
    PyJwtVerifier,
)

ISSUER = "https://issuer.example"
AUDIENCE = "audience"
FUTURE_EXP = 4_000_000_000


async def _app(scope: Scope, receive: Receive, send: Send) -> None:
    return None


def _request(headers: dict[str, str]) -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/resource",
        "root_path": "",
        "query_string": b"",
        "headers": raw,
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("testclient", 123),
        "state": {},
    }
    return Request(scope)


def _middleware(resolver: MembershipResolver, replay_cache: InMemoryReplayCache) -> AuthMiddleware:
    verifier = PyJwtVerifier(issuer=ISSUER, audience=AUDIENCE, jwks_uri=f"{ISSUER}/jwks")
    return AuthMiddleware(
        app=_app,
        verifier=verifier,
        membership_resolver=resolver,
        replay_cache=replay_cache,
    )


async def _active_resolver(tenant_id: str, issuer: str, subject: str) -> Membership:
    return Membership(user_id="resolved-user", tenant_role="viewer")


async def _deny_resolver(tenant_id: str, issuer: str, subject: str) -> Membership | None:
    return None


async def _exploding_resolver(tenant_id: str, issuer: str, subject: str) -> Membership | None:
    raise RuntimeError("database down")


async def _dispatch(
    middleware: AuthMiddleware, request: Request
) -> tuple[Response, dict[str, object]]:
    captured: dict[str, object] = {}

    async def call_next(req: Request) -> Response:
        captured["tenant_id"] = getattr(req.state, "tenant_id", None)
        captured["actor_id"] = getattr(req.state, "actor_id", None)
        captured["tenant_role"] = getattr(req.state, "tenant_role", None)
        captured["verified_sub"] = getattr(req.state, "verified_sub", None)
        return PlainTextResponse("ok")

    response = await middleware.dispatch(request, call_next)
    return response, captured


def _claims(jti: str = "jti-1") -> dict[str, object]:
    return {"sub": "real-sub", "jti": jti, "exp": FUTURE_EXP, "iat": 1}


def _json(response: Response) -> object:
    return json.loads(bytes(response.body))


def test_missing_token_returns_non_enumerating_401() -> None:
    middleware = _middleware(_active_resolver, InMemoryReplayCache())
    response, captured = asyncio.run(_dispatch(middleware, _request({})))
    assert response.status_code == 401
    assert _json(response) == {"error": "unauthorized"}
    assert response.headers["www-authenticate"].startswith("Bearer")
    assert captured == {}


def test_invalid_token_returns_non_enumerating_401() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", side_effect=jwt.PyJWTError("bad")),
    ):
        middleware = _middleware(_active_resolver, InMemoryReplayCache())
        response, captured = asyncio.run(
            _dispatch(middleware, _request({"authorization": "Bearer token"}))
        )
    assert response.status_code == 401
    assert _json(response) == {"error": "unauthorized"}
    assert captured == {}


def test_expired_token_returns_non_enumerating_401() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", side_effect=jwt.ExpiredSignatureError("expired")),
    ):
        middleware = _middleware(_active_resolver, InMemoryReplayCache())
        response, _ = asyncio.run(
            _dispatch(middleware, _request({"authorization": "Bearer token"}))
        )
    assert response.status_code == 401


def test_token_missing_jti_returns_401() -> None:
    claims = {"sub": "real-sub", "exp": FUTURE_EXP, "iat": 1}
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=claims),
    ):
        middleware = _middleware(_active_resolver, InMemoryReplayCache())
        response, captured = asyncio.run(
            _dispatch(middleware, _request({"authorization": "Bearer token"}))
        )
    assert response.status_code == 401
    assert captured == {}


def test_missing_tenant_header_returns_401() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_active_resolver, InMemoryReplayCache())
        response, captured = asyncio.run(
            _dispatch(middleware, _request({"authorization": "Bearer token"}))
        )
    assert response.status_code == 401
    assert captured == {}


def test_client_supplied_identity_is_ignored() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_active_resolver, InMemoryReplayCache())
        request = _request(
            {
                "authorization": "Bearer token",
                "x-tenant-id": "t1",
                "x-actor-id": "attacker",
                "x-user-id": "attacker",
            }
        )
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] == "t1"
    assert captured["actor_id"] == "resolved-user"
    assert captured["verified_sub"] == "real-sub"


def test_active_membership_binds_verified_tenant() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_active_resolver, InMemoryReplayCache())
        request = _request({"authorization": "Bearer token", "x-tenant-id": "tenant-7"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] == "tenant-7"
    assert captured["tenant_role"] == "viewer"


def test_wrong_tenant_is_non_enumerating_403() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_deny_resolver, InMemoryReplayCache())
        request = _request({"authorization": "Bearer token", "x-tenant-id": "other-tenant"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 403
    assert _json(response) == {"error": "forbidden"}
    assert captured == {}


def test_resolver_failure_returns_503() -> None:
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_exploding_resolver, InMemoryReplayCache())
        request = _request({"authorization": "Bearer token", "x-tenant-id": "t1"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 503
    assert _json(response) == {"error": "auth_unavailable"}
    assert captured == {}


def test_public_path_bypasses_auth() -> None:
    middleware = _middleware(_deny_resolver, InMemoryReplayCache())
    request = _request({})
    request.scope["path"] = "/health/live"
    response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] is None


def test_replayed_jti_is_rejected() -> None:
    cache = InMemoryReplayCache()
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims(jti="replay-me")),
    ):
        middleware = _middleware(_active_resolver, cache)
        request = _request({"authorization": "Bearer token", "x-tenant-id": "t1"})
        first, _ = asyncio.run(_dispatch(middleware, request))
        second, _ = asyncio.run(_dispatch(middleware, request))
    assert first.status_code == 200
    assert second.status_code == 401


def test_distinct_jtis_are_accepted() -> None:
    cache = InMemoryReplayCache()
    with patch.object(middleware_auth, "PyJWKClient"):
        for jti in ("a", "b", "c"):
            with patch.object(jwt, "decode", return_value=_claims(jti=jti)):
                middleware = _middleware(_active_resolver, cache)
                request = _request({"authorization": "Bearer token", "x-tenant-id": "t1"})
                response, _ = asyncio.run(_dispatch(middleware, request))
            assert response.status_code == 200


@pytest.mark.parametrize("method", ["OPTIONS"])
def test_options_request_bypasses_auth(method: str) -> None:
    middleware = _middleware(_deny_resolver, InMemoryReplayCache())
    request = _request({})
    request.scope["method"] = method
    response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] is None
    assert captured["actor_id"] is None
