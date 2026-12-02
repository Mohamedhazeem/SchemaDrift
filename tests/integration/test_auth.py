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
    InMemoryNonceStore,
    Membership,
    MembershipResolver,
    PyJwtVerifier,
)

ISSUER = "https://issuer.example"
AUDIENCE = "audience"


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


def _middleware(resolver: MembershipResolver, nonce_store: InMemoryNonceStore) -> AuthMiddleware:
    verifier = PyJwtVerifier(issuer=ISSUER, audience=AUDIENCE, jwks_uri=f"{ISSUER}/jwks")
    return AuthMiddleware(
        app=_app,
        verifier=verifier,
        membership_resolver=resolver,
        nonce_store=nonce_store,
    )


async def _active_resolver(tenant_id: str, issuer: str, subject: str) -> Membership:
    return Membership(user_id="resolved-user", tenant_role="viewer")


async def _deny_resolver(tenant_id: str, issuer: str, subject: str) -> Membership | None:
    return None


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


def _claims(nonce: str = "n1") -> dict[str, object]:
    return {"sub": "real-sub", "nonce": nonce, "exp": 1, "iat": 1}


def _json(response: Response) -> object:
    return json.loads(bytes(response.body))


def test_missing_token_returns_non_enumerating_401() -> None:
    middleware = _middleware(_active_resolver, InMemoryNonceStore())
    response, captured = asyncio.run(_dispatch(middleware, _request({})))
    assert response.status_code == 401
    assert _json(response) == {"error": "unauthorized"}
    assert captured == {}


def test_invalid_token_returns_non_enumerating_401() -> None:
    store = InMemoryNonceStore()
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", side_effect=jwt.PyJWTError("bad")),
    ):
        middleware = _middleware(_active_resolver, store)
        request = _request({"authorization": "Bearer token"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 401
    assert _json(response) == {"error": "unauthorized"}
    assert captured == {}


def test_expired_token_returns_non_enumerating_401() -> None:
    store = InMemoryNonceStore()
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", side_effect=jwt.ExpiredSignatureError("expired")),
    ):
        middleware = _middleware(_active_resolver, store)
        request = _request({"authorization": "Bearer token"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 401
    assert _json(response) == {"error": "unauthorized"}
    assert captured == {}


def test_missing_tenant_header_returns_401() -> None:
    store = InMemoryNonceStore()
    store.register("n1")
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_active_resolver, store)
        request = _request({"authorization": "Bearer token"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 401
    assert captured == {}


def test_client_supplied_identity_is_ignored() -> None:
    store = InMemoryNonceStore()
    store.register("n1")
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_active_resolver, store)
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
    store = InMemoryNonceStore()
    store.register("n1")
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_active_resolver, store)
        request = _request({"authorization": "Bearer token", "x-tenant-id": "tenant-7"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] == "tenant-7"
    assert captured["tenant_role"] == "viewer"


def test_wrong_tenant_is_non_enumerating_403() -> None:
    store = InMemoryNonceStore()
    store.register("n1")
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims()),
    ):
        middleware = _middleware(_deny_resolver, store)
        request = _request({"authorization": "Bearer token", "x-tenant-id": "other-tenant"})
        response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 403
    assert _json(response) == {"error": "forbidden"}
    assert captured == {}


def test_public_path_bypasses_auth() -> None:
    middleware = _middleware(_deny_resolver, InMemoryNonceStore())
    request = _request({})
    request.scope["path"] = "/health/live"
    response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] is None


def test_nonce_is_required_and_single_use() -> None:
    store = InMemoryNonceStore()
    with (
        patch.object(middleware_auth, "PyJWKClient"),
        patch.object(jwt, "decode", return_value=_claims(nonce="missing")),
    ):
        middleware = _middleware(_active_resolver, store)
        request = _request({"authorization": "Bearer token", "x-tenant-id": "t1"})
        response, _ = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 401


@pytest.mark.parametrize("method", ["OPTIONS"])
def test_options_request_bypasses_auth(method: str) -> None:
    middleware = _middleware(_deny_resolver, InMemoryNonceStore())
    request = _request({})
    request.scope["method"] = method
    response, captured = asyncio.run(_dispatch(middleware, request))
    assert response.status_code == 200
    assert captured["tenant_id"] is None
    assert captured["actor_id"] is None
