"""Secret-manager port and local adapter (T018).

A ``secret_ref`` is resolved to a secret value at runtime. Resolved values are
for internal connector use only: they MUST NOT be returned to the API surface or
the frontend, MUST NOT be persisted in application tables (only ``secret_ref`` is
stored), and MUST NOT be logged. The local adapter reads from the environment and
fails closed when a referenced secret is absent.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Protocol, runtime_checkable

_ENV_REF = re.compile(r"^(?:env:)?([A-Za-z_][A-Za-z0-9_]*)$")


class SecretResolutionError(RuntimeError):
    """Raised when a secret_ref cannot be resolved to a value."""


@runtime_checkable
class SecretManager(Protocol):
    def resolve(self, secret_ref: str) -> str: ...


class EnvSecretManager:
    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self._env = os.environ if env is None else env

    def resolve(self, secret_ref: str) -> str:
        match = _ENV_REF.match(secret_ref or "")
        if match is None:
            raise SecretResolutionError("unsupported secret_ref")
        value = self._env.get(match.group(1))
        if not value:
            raise SecretResolutionError("secret is not available")
        return value

    def __repr__(self) -> str:
        return "EnvSecretManager(env-backed)"
