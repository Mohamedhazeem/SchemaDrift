from __future__ import annotations

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from schemadrift.api.security_headers import SecurityHeadersMiddleware, _harden_cookie
from schemadrift.main import app as real_app

_ALLOWED = frozenset({"https://app.example.com"})


def _app(*, allowed_origins: frozenset[str] | None = _ALLOWED) -> FastAPI:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware, allowed_origins=allowed_origins)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/submit")
    async def submit() -> Response:
        response = Response(content=b"{}", media_type="application/json", status_code=200)
        response.set_cookie("session", "abc")
        return response

    return app


def test_security_headers_are_set() -> None:
    client = TestClient(_app())
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cross-origin-resource-policy"] == "same-origin"


def test_hsts_only_over_https() -> None:
    plain = TestClient(_app()).get("/health")
    assert "strict-transport-security" not in plain.headers
    secure = TestClient(_app(), base_url="https://testserver").get("/health")
    assert "max-age=" in secure.headers["strict-transport-security"]


def test_post_with_disallowed_origin_is_rejected() -> None:
    response = TestClient(_app()).post("/submit", headers={"Origin": "https://evil.example.com"})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "ORIGIN_NOT_ALLOWED"


def test_post_with_allowed_origin_passes() -> None:
    response = TestClient(_app()).post("/submit", headers={"Origin": "https://app.example.com"})
    assert response.status_code == 200


def test_post_without_origin_is_allowed() -> None:
    response = TestClient(_app()).post("/submit")
    assert response.status_code == 200


def test_get_with_disallowed_origin_is_allowed() -> None:
    response = TestClient(_app()).get("/health", headers={"Origin": "https://evil.example.com"})
    assert response.status_code == 200


def test_set_cookie_is_hardened() -> None:
    response = TestClient(_app()).post("/submit")
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie or "secure" in cookie.lower()
    assert "HttpOnly" in cookie or "httponly" in cookie.lower()
    assert "samesite=" in cookie.lower()


def test_harden_cookie_preserves_existing_flags() -> None:
    cookie = _harden_cookie("session=abc; Secure; HttpOnly; SameSite=Lax")
    assert cookie.count("Secure") == 1
    assert cookie.count("HttpOnly") == 1
    assert "SameSite=Lax" in cookie


def test_real_app_emits_security_headers() -> None:
    response = TestClient(real_app).get("/health/live")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
