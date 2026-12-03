from __future__ import annotations

import hashlib
import io
import os
import re
import stat
import time
import zipfile
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid5

import httpx
import jwt

_MAX_TOTAL_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_MAX_SINGLE_FILE_BYTES = 5 * 1024 * 1024
_MAX_ENTRIES = 5_000
_MAX_COMPRESSION_RATIO = 1_000
_HTTP_TIMEOUT_SECONDS = 30.0
_JWT_EXPIRY_SECONDS = 540

_ARCHIVE_SUFFIXES = (
    ".zip",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tar.xz",
    ".txz",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
)

_SNAPSHOT_NAMESPACE = UUID("6f2d8f4a-1c3b-5d4e-9a7f-0b1c2d3e4f50")
_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")

_LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".sql": "sql",
    ".go": "go",
    ".java": "java",
    ".rb": "ruby",
    ".rs": "rust",
    ".kt": "kotlin",
    ".cs": "csharp",
    ".md": "markdown",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".sh": "shell",
    ".txt": "text",
}


class ArchiveRejectedError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    content_hash: bytes
    byte_size: int
    language: str


@dataclass(frozen=True, slots=True)
class SourceCoverage:
    file_count: int
    entry_count: int
    total_bytes: int
    skipped_directories: int
    truncated: bool
    note: str


@dataclass(frozen=True, slots=True)
class SourceArchive:
    snapshot_id: UUID
    commit_sha: str
    files: tuple[SourceFile, ...]
    truncated: bool
    coverage: SourceCoverage


class RepositorySource(Protocol):
    def fetch(self, tenant_id: UUID, project_id: UUID) -> SourceArchive: ...


def _classify(info: zipfile.ZipInfo) -> str:
    """Classify a ZIP entry.

    The ZIP format cannot encode hard links (only regular files, directories and
    symlinks), and extraction here only reads entry bytes and never creates
    filesystem links, so a hard-link escape is structurally impossible. Any entry
    whose Unix mode is not a regular file or directory is rejected as ``special``.
    """
    name = info.filename
    mode = info.external_attr >> 16
    if name.endswith("/"):
        return "dir"
    if stat.S_IFMT(mode) == 0:
        return "file"
    if stat.S_ISDIR(mode):
        return "dir"
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_ISREG(mode):
        return "file"
    return "special"


def _normalize(name: str) -> str:
    if not name:
        raise ArchiveRejectedError("empty entry name")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or _DRIVE_PREFIX.match(normalized):
        raise ArchiveRejectedError(f"absolute path rejected: {name!r}")
    if any(segment == ".." for segment in normalized.split("/")):
        raise ArchiveRejectedError(f"path traversal rejected: {name!r}")
    return normalized


def _language(path: str) -> str:
    suffix = os.path.splitext(path)[1].lower()
    return _LANGUAGE_BY_SUFFIX.get(suffix, "unknown")


def _is_nested_archive(path: str) -> bool:
    lowered = path.lower()
    return any(lowered.endswith(suffix) for suffix in _ARCHIVE_SUFFIXES)


def _commit_sha(files: tuple[SourceFile, ...]) -> str:
    digest = hashlib.sha256()
    for source_file in sorted(files, key=lambda item: item.path):
        digest.update(source_file.path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(source_file.content_hash)
        digest.update(b"\0")
    return digest.hexdigest()


def _extract(
    archive: zipfile.ZipFile,
    *,
    max_total_bytes: int,
    max_file_bytes: int,
    max_entries: int,
) -> tuple[tuple[SourceFile, ...], SourceCoverage]:
    files: list[SourceFile] = []
    seen: set[str] = set()
    skipped_directories = 0
    total_bytes = 0
    entry_count = 0

    infos = archive.infolist()
    if len(infos) > max_entries:
        raise ArchiveRejectedError(f"entry count {len(infos)} exceeds cap {max_entries}")

    for info in infos:
        entry_count += 1
        kind = _classify(info)
        if kind == "dir":
            skipped_directories += 1
            continue
        if kind == "symlink":
            raise ArchiveRejectedError(f"symlink rejected: {info.filename!r}")
        if kind == "special":
            raise ArchiveRejectedError(f"special file rejected: {info.filename!r}")

        path = _normalize(info.filename)
        if path in seen:
            raise ArchiveRejectedError(f"duplicate entry rejected: {path!r}")
        seen.add(path)

        if _is_nested_archive(path):
            raise ArchiveRejectedError(f"nested archive rejected: {path!r}")

        if info.file_size > max_file_bytes:
            raise ArchiveRejectedError(
                f"file {path!r} size {info.file_size} exceeds cap {max_file_bytes}"
            )
        total_bytes += info.file_size
        if total_bytes > max_total_bytes:
            raise ArchiveRejectedError(f"total uncompressed size exceeds cap {max_total_bytes}")

        if info.compress_size > 0 and info.file_size // info.compress_size > _MAX_COMPRESSION_RATIO:
            raise ArchiveRejectedError(
                f"file {path!r} compression ratio exceeds cap {_MAX_COMPRESSION_RATIO}"
            )

        data = archive.read(info)
        if len(data) > max_file_bytes:
            raise ArchiveRejectedError(
                f"file {path!r} decompressed size exceeds cap {max_file_bytes}"
            )
        files.append(
            SourceFile(
                path=path,
                content_hash=hashlib.sha256(data).digest(),
                byte_size=len(data),
                language=_language(path),
            )
        )

    ordered = tuple(sorted(files, key=lambda item: item.path))
    truncated = not ordered
    note = (
        "no approved regular files found in archive"
        if truncated
        else "all approved regular files extracted within limits"
    )
    coverage = SourceCoverage(
        file_count=len(ordered),
        entry_count=entry_count,
        total_bytes=sum(item.byte_size for item in ordered),
        skipped_directories=skipped_directories,
        truncated=truncated,
        note=note,
    )
    return ordered, coverage


class LocalZipSource:
    def __init__(
        self,
        archive_path: str,
        *,
        max_total_bytes: int = _MAX_TOTAL_UNCOMPRESSED_BYTES,
        max_file_bytes: int = _MAX_SINGLE_FILE_BYTES,
        max_entries: int = _MAX_ENTRIES,
    ) -> None:
        self._archive_path = archive_path
        self._max_total_bytes = max_total_bytes
        self._max_file_bytes = max_file_bytes
        self._max_entries = max_entries

    def fetch(self, tenant_id: UUID, project_id: UUID) -> SourceArchive:
        del tenant_id, project_id
        with zipfile.ZipFile(self._archive_path) as archive:
            ordered, coverage = _extract(
                archive,
                max_total_bytes=self._max_total_bytes,
                max_file_bytes=self._max_file_bytes,
                max_entries=self._max_entries,
            )
        commit_sha = _commit_sha(ordered)
        return SourceArchive(
            snapshot_id=uuid5(_SNAPSHOT_NAMESPACE, commit_sha),
            commit_sha=commit_sha,
            files=ordered,
            truncated=coverage.truncated,
            coverage=coverage,
        )


class GitHubSourceError(RuntimeError):
    """Raised when the GitHub App read path is unconfigured or an API call fails."""


class SecretResolver(Protocol):
    """Resolve a ``secret_ref`` to the GitHub App private key PEM at runtime."""

    def resolve(self, secret_ref: str) -> str: ...


class GitHubAppSource:
    """Read-only GitHub App snapshot source (T060, ADR-0006).

    Mints a short-lived installation token from the App private key (referenced by
    ``secret_ref`` only), downloads the repository zipball at a pinned ref, and
    reuses the same safe-extraction validation as :class:`LocalZipSource`. It never
    persists the private key or token, and fails closed when unconfigured. Network
    egress is limited to the configured ``api_base`` (default ``https://api.github.com``).
    """

    def __init__(
        self,
        *,
        app_id: str,
        installation_id: str,
        private_key_secret_ref: str,
        secret_resolver: SecretResolver,
        api_base: str = "https://api.github.com",
        owner: str,
        repo: str,
        ref: str,
        max_total_bytes: int = _MAX_TOTAL_UNCOMPRESSED_BYTES,
        max_file_bytes: int = _MAX_SINGLE_FILE_BYTES,
        max_entries: int = _MAX_ENTRIES,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._app_id = app_id
        self._installation_id = installation_id
        self._private_key_secret_ref = private_key_secret_ref
        self._secret = secret_resolver
        self._api_base = api_base.rstrip("/")
        self._owner = owner
        self._repo = repo
        self._ref = ref
        self._max_total_bytes = max_total_bytes
        self._max_file_bytes = max_file_bytes
        self._max_entries = max_entries
        self._transport = transport

    def _installation_token(self) -> str:
        private_key = self._secret.resolve(self._private_key_secret_ref)
        now = int(time.time())
        token = jwt.encode(
            {"iat": now, "exp": now + _JWT_EXPIRY_SECONDS, "iss": self._app_id},
            private_key,
            algorithm="RS256",
        )
        return str(token)

    async def fetch(self, tenant_id: UUID, project_id: UUID) -> SourceArchive:
        del tenant_id, project_id
        app_token = self._installation_token()
        headers = {
            "Authorization": f"Bearer {app_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        async with httpx.AsyncClient(
            timeout=_HTTP_TIMEOUT_SECONDS, transport=self._transport
        ) as client:
            token_response = await client.post(
                f"{self._api_base}/app/installations/{self._installation_id}/access_tokens",
                headers=headers,
            )
            if token_response.status_code != 201:
                raise GitHubSourceError("installation token mint failed")
            installation_token = token_response.json()["token"]
            zip_response = await client.get(
                f"{self._api_base}/repos/{self._owner}/{self._repo}/zipball/{self._ref}",
                headers={
                    "Authorization": f"Bearer {installation_token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        if zip_response.status_code != 200:
            raise GitHubSourceError("repository zipball fetch failed")
        payload = zip_response.content
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            ordered, coverage = _extract(
                archive,
                max_total_bytes=self._max_total_bytes,
                max_file_bytes=self._max_file_bytes,
                max_entries=self._max_entries,
            )
        commit_sha = _commit_sha(ordered)
        return SourceArchive(
            snapshot_id=uuid5(_SNAPSHOT_NAMESPACE, commit_sha),
            commit_sha=commit_sha,
            files=ordered,
            truncated=coverage.truncated,
            coverage=coverage,
        )


__all__ = [
    "ArchiveRejectedError",
    "GitHubAppSource",
    "GitHubSourceError",
    "LocalZipSource",
    "RepositorySource",
    "SourceArchive",
    "SourceCoverage",
    "SourceFile",
]
