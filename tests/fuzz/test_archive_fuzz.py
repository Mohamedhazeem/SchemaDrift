from __future__ import annotations

import hashlib
import random
import stat
import zipfile
from pathlib import Path
from uuid import UUID

import pytest

from schemadrift_mcp.tools.repository_source import (
    ArchiveRejectedError,
    LocalZipSource,
    SourceArchive,
)

_TENANT = UUID("00000000-0000-0000-0000-000000000001")
_PROJECT = UUID("00000000-0000-0000-0000-000000000002")
_ITERATIONS = 200

_SAFE_NAMES = ("src/a.py", "db/b.sql", "README.md", "pkg/x.ts", "a/b/c.json", "main.go")
_BAD_NAMES = ("../evil.py", "/etc/passwd", "a/../../b.py", "C:\\win\\x.py", "..\\x.py", "./../y.py")


def _write_zip(path: Path, entries: list[tuple[str, bytes, str]]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data, kind in entries:
            if kind == "symlink":
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, data)
            else:
                archive.writestr(name, data)
    return path


def _source(path: Path) -> LocalZipSource:
    return LocalZipSource(str(path))


def _benign_entries(rng: random.Random) -> list[tuple[str, bytes, str]]:
    count = rng.randint(0, 5)
    names = rng.sample(_SAFE_NAMES, k=min(count, len(_SAFE_NAMES)))
    entries: list[tuple[str, bytes, str]] = []
    for name in names:
        data = bytes(rng.randrange(256) for _ in range(rng.randint(0, 40)))
        entries.append((name, data, "file"))
    return entries


def _malicious_entries(rng: random.Random) -> list[tuple[str, bytes, str]]:
    entries = _benign_entries(rng)
    mode = rng.randrange(3)
    if mode == 0:
        entries.append((rng.choice(_BAD_NAMES), b"x", "file"))
    elif mode == 1:
        entries.append(("link.py", b"/etc/passwd", "symlink"))
    else:
        entries.append(("dup.py", b"1", "file"))
        entries.append(("dup.py", b"2", "file"))
    return entries


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_archive_rejects_malicious(seeds: tuple[int, ...], tmp_path: Path) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            entries = _malicious_entries(rng)
            archive = _write_zip(tmp_path / "malicious.zip", entries)
            with pytest.raises(ArchiveRejectedError):
                _source(archive).fetch(_TENANT, _PROJECT)


def test_archive_benign_yields_valid_archive(seeds: tuple[int, ...], tmp_path: Path) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        for _ in range(_ITERATIONS):
            entries = _benign_entries(rng)
            expected = {name: data for name, data, _ in entries}
            archive = _write_zip(tmp_path / "benign.zip", entries)

            result = _source(archive).fetch(_TENANT, _PROJECT)

            assert isinstance(result, SourceArchive)
            paths = [source_file.path for source_file in result.files]
            assert paths == sorted(expected)
            assert result.truncated is (len(expected) == 0)
            assert isinstance(result.snapshot_id, UUID)
            for source_file in result.files:
                data = expected[source_file.path]
                assert source_file.content_hash == hashlib.sha256(data).digest()
                assert source_file.byte_size == len(data)


def test_archive_is_deterministic(seeds: tuple[int, ...], tmp_path: Path) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        entries = _benign_entries(rng)

        first = _source(_write_zip(tmp_path / "first.zip", entries)).fetch(_TENANT, _PROJECT)
        second = _source(_write_zip(tmp_path / "second.zip", entries)).fetch(_TENANT, _PROJECT)

        assert first.commit_sha == second.commit_sha
        assert first.snapshot_id == second.snapshot_id
        assert [f.path for f in first.files] == [f.path for f in second.files]


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_archive_malicious_is_deterministic(seeds: tuple[int, ...], tmp_path: Path) -> None:
    for seed in seeds:
        rng = random.Random(seed)
        entries = _malicious_entries(rng)

        with pytest.raises(ArchiveRejectedError):
            _source(_write_zip(tmp_path / "m1.zip", entries)).fetch(_TENANT, _PROJECT)
        with pytest.raises(ArchiveRejectedError):
            _source(_write_zip(tmp_path / "m2.zip", entries)).fetch(_TENANT, _PROJECT)
