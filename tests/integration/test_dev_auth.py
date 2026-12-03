from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from schemadrift.api.auth_config import DevTokenVerifier
from schemadrift.api.middleware_auth import AuthError

ISSUER = "schemadrift-dev"
AUDIENCE = "schemadrift-api"
_PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE_PEM = _PRIVATE.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
_PUBLIC_B64 = base64.b64encode(
    _PRIVATE.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
).decode()


def _verifier() -> DevTokenVerifier:
    return DevTokenVerifier(public_key_b64=_PUBLIC_B64, issuer=ISSUER, audience=AUDIENCE)


def _token(**overrides: object) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "00000000-0000-4000-8000-000000000002",
        "email": "dev@schemadrift.local",
        "tenant_id": "00000000-0000-4000-8000-000000000001",
        "jti": "unique-jti",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    claims.update(overrides)
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256")


def test_valid_token_verifies() -> None:
    identity = _verifier().verify(_token())
    assert identity.subject == "00000000-0000-4000-8000-000000000002"
    assert identity.jti == "unique-jti"


def test_expired_token_rejected() -> None:
    past = int((datetime.now(UTC) - timedelta(hours=2)).timestamp())
    with pytest.raises(AuthError) as excinfo:
        _verifier().verify(_token(iat=past, exp=past + 60))
    assert excinfo.value.status_code == 401


def test_wrong_audience_rejected() -> None:
    with pytest.raises(AuthError):
        _verifier().verify(_token(aud="someone-else"))


def test_wrong_issuer_rejected() -> None:
    with pytest.raises(AuthError):
        _verifier().verify(_token(iss="https://evil.example.com"))


def test_tampered_signature_rejected() -> None:
    token = _token()
    header, payload, _ = token.split(".")
    forged = f"{header}.{payload}." + base64.urlsafe_b64encode(b"0" * 256).decode().rstrip("=")
    with pytest.raises(AuthError):
        _verifier().verify(forged)


def test_missing_jti_rejected() -> None:
    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "iat": 1, "exp": 4_000_000_000}
    token = jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256")
    with pytest.raises(AuthError):
        _verifier().verify(token)
