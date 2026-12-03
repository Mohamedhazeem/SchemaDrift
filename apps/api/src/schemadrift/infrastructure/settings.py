"""Runtime settings for escalated external adapters (ADR-0006).

Framework-free: reads only ``os.environ`` so it adds no dependency and stays
inside the composition boundary. Secrets are referenced by ``*_SECRET_REF`` names
only; raw key material is never read here. When the GitHub App is unconfigured the
adapters fail closed (typed escalation error, no I/O).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

_DEFAULT_API_BASE = "https://api.github.com"


@dataclass(frozen=True, slots=True)
class GitHubSettings:
    app_id: str | None
    installation_id: str | None
    private_key_secret_ref: str | None
    api_base: str

    @property
    def configured(self) -> bool:
        return bool(self.app_id and self.installation_id and self.private_key_secret_ref)


def load_github_settings(environ: dict[str, str] | None = None) -> GitHubSettings:
    env = os.environ if environ is None else environ
    api_base = env.get("GITHUB_API_BASE", _DEFAULT_API_BASE).rstrip("/")
    return GitHubSettings(
        app_id=env.get("GITHUB_APP_ID") or None,
        installation_id=env.get("GITHUB_APP_INSTALLATION_ID") or None,
        private_key_secret_ref=env.get("GITHUB_APP_PRIVATE_KEY_SECRET_REF") or None,
        api_base=api_base,
    )


__all__ = ["GitHubSettings", "load_github_settings"]
