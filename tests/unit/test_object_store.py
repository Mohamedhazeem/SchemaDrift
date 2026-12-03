import pytest

from schemadrift.infrastructure.object_store import S3ObjectStore, _object_key
from schemadrift_core.application.ports.object_store import (
    DEFAULT_URL_TTL_SECONDS,
    MAX_URL_TTL_SECONDS,
    ObjectRef,
)


@pytest.mark.parametrize(
    "artifact_key",
    ["..", "../x", "a/../b", "a//b", "/abs", "a/./b", "", "a/"],
)
def test_object_key_rejects_unsafe_artifact_key(artifact_key: str) -> None:
    with pytest.raises(ValueError):
        _object_key("t1", artifact_key)


@pytest.mark.parametrize("tenant_id", ["", "t/1", "../t", "t 1"])
def test_object_key_rejects_unsafe_tenant_id(tenant_id: str) -> None:
    with pytest.raises(ValueError):
        _object_key(tenant_id, "file.json")


def test_object_key_forces_tenant_prefix() -> None:
    assert _object_key("t1", "dir/file.json") == "tenants/t1/artifacts/dir/file.json"


@pytest.fixture
def store() -> S3ObjectStore:
    return S3ObjectStore(
        endpoint="https://s3.example.com",
        bucket="bucket",
        access_key="access",
        secret_key="secret",
    )


def test_signed_url_ttl_is_capped(store: S3ObjectStore) -> None:
    ref = ObjectRef(tenant_id="t1", artifact_key="dir/file.json")
    url = store.signed_url(ref, expires_seconds=MAX_URL_TTL_SECONDS)
    assert f"X-Amz-Expires={MAX_URL_TTL_SECONDS}" in url
    with pytest.raises(ValueError):
        store.signed_url(ref, expires_seconds=MAX_URL_TTL_SECONDS + 1)
    with pytest.raises(ValueError):
        store.signed_url(ref, expires_seconds=0)


def test_signed_url_default_ttl(store: S3ObjectStore) -> None:
    ref = ObjectRef(tenant_id="t1", artifact_key="dir/file.json")
    url = store.signed_url(ref)
    assert f"X-Amz-Expires={DEFAULT_URL_TTL_SECONDS}" in url


def test_signed_url_rejects_unsafe_key(store: S3ObjectStore) -> None:
    ref = ObjectRef(tenant_id="t1", artifact_key="../escape")
    with pytest.raises(ValueError):
        store.signed_url(ref)
