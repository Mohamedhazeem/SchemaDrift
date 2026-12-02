"""S3-compatible object-store adapter (T017).

Implements the framework-free ObjectStore port using only the standard library
(AWS SigV4 request signing and query-string presigning). Configuration is read
from the environment; secret values are never logged or included in errors.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import urllib.error
import urllib.request
from collections.abc import Mapping
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

from schemadrift_core.application.ports.object_store import (
    DEFAULT_URL_TTL_SECONDS,
    MAX_URL_TTL_SECONDS,
    ObjectRef,
)

_SAFE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/-")
_SERVICE = "s3"
_ALGORITHM = "AWS4-HMAC-SHA256"


class ObjectStoreError(RuntimeError):
    """Raised when the object store is misconfigured or a request fails."""


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _amz_dates(now: datetime | None = None) -> tuple[str, str]:
    current = now or datetime.now(UTC)
    return current.strftime("%Y%m%dT%H%M%SZ"), current.strftime("%Y%m%d")


def _derive_signing_key(secret: str, datestamp: str, region: str) -> bytes:
    key = ("AWS4" + secret).encode("utf-8")
    for message in (datestamp, region, _SERVICE, "aws4_request"):
        key = hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()
    return key


def _is_safe(value: str) -> bool:
    return bool(value) and all(char in _SAFE_CHARS for char in value)


def _object_key(tenant_id: str, artifact_key: str) -> str:
    if not _is_safe(tenant_id) or "/" in tenant_id:
        raise ValueError("invalid tenant_id")
    if not _is_safe(artifact_key) or artifact_key.startswith("/"):
        raise ValueError("invalid artifact_key")
    if any(segment in ("", ".", "..") for segment in artifact_key.split("/")):
        raise ValueError("invalid artifact_key")
    return f"tenants/{tenant_id}/artifacts/{artifact_key}"


class S3ObjectStore:
    def __init__(
        self,
        *,
        endpoint: str,
        bucket: str,
        access_key: str,
        secret_key: str,
        region: str = "us-east-1",
        timeout: float = 30.0,
    ) -> None:
        parts = urlsplit(endpoint)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ObjectStoreError("object store endpoint is not configured")
        if not bucket or not access_key or not secret_key:
            raise ObjectStoreError("object store is not configured")
        self._scheme = parts.scheme
        self._host = parts.netloc
        self._base_path = parts.path.rstrip("/")
        self._bucket = bucket
        self._access_key = access_key
        self._secret_key = secret_key
        self._region = region
        self._timeout = timeout

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> S3ObjectStore:
        source = os.environ if env is None else env
        endpoint = source.get("OBJECT_STORAGE_ENDPOINT", "")
        bucket = source.get("OBJECT_STORAGE_BUCKET", "")
        access_key = source.get("OBJECT_STORAGE_ACCESS_KEY", "")
        secret_key = source.get("OBJECT_STORAGE_SECRET_KEY", "")
        region = source.get("OBJECT_STORAGE_REGION", "us-east-1")
        missing = [
            name
            for name, value in (
                ("OBJECT_STORAGE_ENDPOINT", endpoint),
                ("OBJECT_STORAGE_BUCKET", bucket),
                ("OBJECT_STORAGE_ACCESS_KEY", access_key),
                ("OBJECT_STORAGE_SECRET_KEY", secret_key),
            )
            if not value
        ]
        if missing:
            raise ObjectStoreError("object store is not configured")
        return cls(
            endpoint=endpoint,
            bucket=bucket,
            access_key=access_key,
            secret_key=secret_key,
            region=region,
        )

    def __repr__(self) -> str:
        return f"S3ObjectStore(endpoint={self._scheme}://{self._host}, bucket={self._bucket})"

    def _url_path(self, key: str) -> str:
        return f"{self._base_path}/{self._bucket}/{key}"

    def _signed_headers(
        self,
        method: str,
        key: str,
        payload_hash: str,
        content_type: str | None,
    ) -> dict[str, str]:
        amzdate, datestamp = _amz_dates()
        headers = {
            "host": self._host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amzdate,
        }
        if content_type is not None:
            headers["content-type"] = content_type
        signed_headers = ";".join(sorted(headers))
        canonical_headers = "".join(f"{name}:{headers[name].strip()}\n" for name in sorted(headers))
        canonical_request = "\n".join(
            [method, self._url_path(key), "", canonical_headers, signed_headers, payload_hash]
        )
        scope = f"{datestamp}/{self._region}/{_SERVICE}/aws4_request"
        string_to_sign = "\n".join(
            [_ALGORITHM, amzdate, scope, _sha256_hex(canonical_request.encode("utf-8"))]
        )
        signature = hmac.new(
            _derive_signing_key(self._secret_key, datestamp, self._region),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        authorization = (
            f"{_ALGORITHM} Credential={self._access_key}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        outgoing = {name: value for name, value in headers.items() if name != "host"}
        outgoing["Authorization"] = authorization
        return outgoing

    def _request(
        self,
        method: str,
        key: str,
        data: bytes | None = None,
        content_type: str | None = None,
    ) -> bytes:
        payload = data or b""
        headers = self._signed_headers(method, key, _sha256_hex(payload), content_type)
        url = f"{self._scheme}://{self._host}{self._url_path(key)}"
        request = urllib.request.Request(
            url,
            data=payload if method == "PUT" else None,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # nosec
                return bytes(response.read())
        except urllib.error.HTTPError:
            raise ObjectStoreError("object store request failed") from None
        except urllib.error.URLError:
            raise ObjectStoreError("object store is unreachable") from None

    def _presign(self, key: str, expires_seconds: int) -> str:
        amzdate, datestamp = _amz_dates()
        scope = f"{datestamp}/{self._region}/{_SERVICE}/aws4_request"
        credential = f"{self._access_key}/{scope}"
        params = {
            "X-Amz-Algorithm": _ALGORITHM,
            "X-Amz-Credential": credential,
            "X-Amz-Date": amzdate,
            "X-Amz-Expires": str(expires_seconds),
            "X-Amz-SignedHeaders": "host",
        }
        canonical_query = "&".join(
            f"{quote(name, safe='')}={quote(value, safe='')}"
            for name, value in sorted(params.items())
        )
        canonical_request = "\n".join(
            [
                "GET",
                self._url_path(key),
                canonical_query,
                f"host:{self._host}\n",
                "host",
                "UNSIGNED-PAYLOAD",
            ]
        )
        string_to_sign = "\n".join(
            [_ALGORITHM, amzdate, scope, _sha256_hex(canonical_request.encode("utf-8"))]
        )
        signature = hmac.new(
            _derive_signing_key(self._secret_key, datestamp, self._region),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return (
            f"{self._scheme}://{self._host}{self._url_path(key)}"
            f"?{canonical_query}&X-Amz-Signature={signature}"
        )

    def put_object(
        self,
        tenant_id: str,
        artifact_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> ObjectRef:
        key = _object_key(tenant_id, artifact_key)
        self._request("PUT", key, data, content_type)
        return ObjectRef(tenant_id=tenant_id, artifact_key=artifact_key)

    def get_object(self, ref: ObjectRef) -> bytes:
        return self._request("GET", _object_key(ref.tenant_id, ref.artifact_key))

    def delete_object(self, ref: ObjectRef) -> None:
        self._request("DELETE", _object_key(ref.tenant_id, ref.artifact_key))

    def signed_url(
        self,
        ref: ObjectRef,
        *,
        expires_seconds: int = DEFAULT_URL_TTL_SECONDS,
    ) -> str:
        if not 1 <= expires_seconds <= MAX_URL_TTL_SECONDS:
            raise ValueError("expires_seconds out of range")
        key = _object_key(ref.tenant_id, ref.artifact_key)
        return self._presign(key, expires_seconds)
