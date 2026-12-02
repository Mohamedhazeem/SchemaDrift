from __future__ import annotations

import hashlib
import os
import re
import stat
import zipfile
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid5

_MAX_TOTAL_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_MAX_SINGLE_FILE_BYTES = 5 * 1024 * 1024
_MAX_ENTRIES = 5_000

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


def _commit_sha(files: tuple[SourceFile, ...]) -> str:
    digest = hashlib.sha256()
    for source_file in sorted(files, key=lambda item: item.path):
        digest.update(source_file.path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(source_file.content_hash)
        digest.update(b"\0")
    return digest.hexdigest()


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
        files: list[SourceFile] = []
        seen: set[str] = set()
        skipped_directories = 0
        total_bytes = 0
        entry_count = 0

        with zipfile.ZipFile(self._archive_path) as archive:
            infos = archive.infolist()
            if len(infos) > self._max_entries:
                raise ArchiveRejectedError(
                    f"entry count {len(infos)} exceeds cap {self._max_entries}"
                )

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

                if info.file_size > self._max_file_bytes:
                    raise ArchiveRejectedError(
                        f"file {path!r} size {info.file_size} exceeds cap {self._max_file_bytes}"
                    )
                total_bytes += info.file_size
                if total_bytes > self._max_total_bytes:
                    raise ArchiveRejectedError(
                        f"total uncompressed size exceeds cap {self._max_total_bytes}"
                    )

                data = archive.read(info)
                if len(data) > self._max_file_bytes:
                    raise ArchiveRejectedError(
                        f"file {path!r} decompressed size exceeds cap {self._max_file_bytes}"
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
        commit_sha = _commit_sha(ordered)
        truncated = not ordered
        if truncated:
            note = "no approved regular files found in archive"
        else:
            note = "all approved regular files extracted within limits"
        coverage = SourceCoverage(
            file_count=len(ordered),
            entry_count=entry_count,
            total_bytes=sum(item.byte_size for item in ordered),
            skipped_directories=skipped_directories,
            truncated=truncated,
            note=note,
        )
        return SourceArchive(
            snapshot_id=uuid5(_SNAPSHOT_NAMESPACE, commit_sha),
            commit_sha=commit_sha,
            files=ordered,
            truncated=truncated,
            coverage=coverage,
        )


__all__ = [
    "ArchiveRejectedError",
    "LocalZipSource",
    "RepositorySource",
    "SourceArchive",
    "SourceCoverage",
    "SourceFile",
]
