import pytest

from schemadrift.infrastructure.secrets import EnvSecretManager, SecretResolutionError


def test_env_prefixed_and_bare_refs_resolve() -> None:
    manager = EnvSecretManager(env={"DB_PASSWORD": "s3cr3t"})
    assert manager.resolve("env:DB_PASSWORD") == "s3cr3t"
    assert manager.resolve("DB_PASSWORD") == "s3cr3t"


@pytest.mark.parametrize("ref", ["env:MISSING", "", "env:", "bad ref", "env:1BAD", "env:A-B"])
def test_unknown_or_empty_ref_fails_closed(ref: str) -> None:
    manager = EnvSecretManager(env={})
    with pytest.raises(SecretResolutionError):
        manager.resolve(ref)


def test_empty_env_value_fails_closed() -> None:
    manager = EnvSecretManager(env={"EMPTY": ""})
    with pytest.raises(SecretResolutionError):
        manager.resolve("EMPTY")


def test_repr_redacts_secret_values() -> None:
    manager = EnvSecretManager(env={"DB_PASSWORD": "s3cr3t"})
    text = repr(manager)
    assert text == "EnvSecretManager(env-backed)"
    assert "s3cr3t" not in text
