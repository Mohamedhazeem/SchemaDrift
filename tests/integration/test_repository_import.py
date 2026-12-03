from __future__ import annotations

import hashlib
import stat
import zipfile
from pathlib import Path
from uuid import UUID

import pytest

from schemadrift_mcp.tools.repository_source import (
    ArchiveRejectedError,
    LocalZipSource,
    RepositorySource,
    SourceArchive,
    SourceFile,
)

_TENANT = UUID("00000000-0000-0000-0000-000000000001")
_PROJECT = UUID("00000000-0000-0000-0000-000000000002")


def _write_zip(path: Path, entries: list[tuple[str, bytes]]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return path


def _write_symlink_zip(path: Path, name: str, target: str) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        info = zipfile.ZipInfo(name)
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, target)
    return path


def _source(path: Path, **kwargs: int) -> LocalZipSource:
    return LocalZipSource(str(path), **kwargs)  # type: ignore[arg-type]


def test_valid_zip_yields_files_with_hashes(tmp_path: Path) -> None:
    payload_a = b"print('hello')\n"
    payload_b = b"SELECT 1;\n"
    archive = _write_zip(
        tmp_path / "repo.zip",
        [("src/a.py", payload_a), ("db/b.sql", payload_b)],
    )

    result = _source(archive).fetch(_TENANT, _PROJECT)

    assert isinstance(result, SourceArchive)
    assert [f.path for f in result.files] == ["db/b.sql", "src/a.py"]
    by_path = {f.path: f for f in result.files}
    assert by_path["src/a.py"].content_hash == hashlib.sha256(payload_a).digest()
    assert by_path["db/b.sql"].content_hash == hashlib.sha256(payload_b).digest()
    assert by_path["src/a.py"].byte_size == len(payload_a)
    assert by_path["src/a.py"].language == "python"
    assert by_path["db/b.sql"].language == "sql"
    assert result.truncated is False
    assert result.coverage.file_count == 2
    assert isinstance(result.snapshot_id, UUID)


def test_commit_sha_is_deterministic_across_runs(tmp_path: Path) -> None:
    entries = [("a.py", b"a\n"), ("b.py", b"b\n")]
    first = _source(_write_zip(tmp_path / "one.zip", entries)).fetch(_TENANT, _PROJECT)
    second = _source(_write_zip(tmp_path / "two.zip", entries)).fetch(_TENANT, _PROJECT)

    assert first.commit_sha == second.commit_sha
    assert first.snapshot_id == second.snapshot_id


def test_traversal_entry_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "traversal.zip", [("../evil.py", b"x")])

    with pytest.raises(ArchiveRejectedError):
        _source(archive).fetch(_TENANT, _PROJECT)


def test_absolute_path_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "absolute.zip", [("/etc/passwd", b"x")])

    with pytest.raises(ArchiveRejectedError):
        _source(archive).fetch(_TENANT, _PROJECT)


def test_symlink_rejected(tmp_path: Path) -> None:
    archive = _write_symlink_zip(tmp_path / "link.zip", "link.py", "/etc/passwd")

    with pytest.raises(ArchiveRejectedError):
        _source(archive).fetch(_TENANT, _PROJECT)


def test_duplicate_entry_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "dup.zip", [("a.py", b"1"), ("a.py", b"2")])

    with pytest.raises(ArchiveRejectedError):
        _source(archive).fetch(_TENANT, _PROJECT)


def test_total_uncompressed_cap_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "bomb.zip", [("a.py", b"x" * 100)])

    with pytest.raises(ArchiveRejectedError):
        _source(archive, max_total_bytes=10).fetch(_TENANT, _PROJECT)


def test_oversized_single_file_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "big.zip", [("a.py", b"x" * 100)])

    with pytest.raises(ArchiveRejectedError):
        _source(archive, max_file_bytes=10).fetch(_TENANT, _PROJECT)


def test_entry_count_cap_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "many.zip", [("a.py", b"1"), ("b.py", b"2")])

    with pytest.raises(ArchiveRejectedError):
        _source(archive, max_entries=1).fetch(_TENANT, _PROJECT)


def test_empty_zip_is_truncated_with_coverage(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "empty.zip", [])

    result = _source(archive).fetch(_TENANT, _PROJECT)

    assert result.files == ()
    assert result.truncated is True
    assert result.coverage.file_count == 0
    assert result.coverage.note


def test_directory_entries_are_skipped(tmp_path: Path) -> None:
    archive = tmp_path / "dirs.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("src/", b"")
        zf.writestr("src/a.py", b"a\n")

    result = _source(archive).fetch(_TENANT, _PROJECT)

    assert [f.path for f in result.files] == ["src/a.py"]
    assert result.coverage.skipped_directories == 1
    assert result.truncated is False


def test_protocol_structural_conformance(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "repo.zip", [("a.py", b"a\n")])
    source: RepositorySource = _source(archive)

    result = source.fetch(_TENANT, _PROJECT)

    assert isinstance(result, SourceArchive)
    assert isinstance(result.files[0], SourceFile)


def test_nested_archive_rejected(tmp_path: Path) -> None:
    archive = _write_zip(tmp_path / "nested.zip", [("inner.zip", b"PK\x03\x04")])

    with pytest.raises(ArchiveRejectedError):
        _source(archive).fetch(_TENANT, _PROJECT)


def test_high_compression_ratio_rejected(tmp_path: Path) -> None:
    archive = tmp_path / "ratio.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.py", b"\x00" * 2_000_000)

    with pytest.raises(ArchiveRejectedError):
        _source(archive).fetch(_TENANT, _PROJECT)
