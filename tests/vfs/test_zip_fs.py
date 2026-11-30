"""Panel ZIP path parsing and decoded-name indexing for stream transfers (vfs/zip_fs.py, #317)."""
from __future__ import annotations

import errno
import zipfile
from pathlib import Path

import pytest
from fsspec.implementations.zip import ZipFileSystem

from atbcmder.vfs.zip_fs import parse_panel_zip_path, prepare_zip_filesystem


def _make_zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def _open(path: Path) -> ZipFileSystem:
    fs = ZipFileSystem(fo=str(path))
    prepare_zip_filesystem(fs)
    return fs


# ---------------------------------------------------------------------------
# parse_panel_zip_path
# ---------------------------------------------------------------------------

def test_parse_splits_archive_and_member(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "a.zip", {"dir/f.txt": b"x"})
    assert parse_panel_zip_path(f"{archive}/dir/f.txt") == (str(archive), "dir/f.txt")


def test_parse_archive_root_has_empty_member(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "a.zip", {"f.txt": b"x"})
    assert parse_panel_zip_path(str(archive)) == (str(archive), "")
    assert parse_panel_zip_path(f"{archive}/") == (str(archive), "")


def test_parse_extension_is_case_insensitive(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "A.ZIP", {"f.txt": b"x"})
    assert parse_panel_zip_path(f"{archive}/f.txt") == (str(archive), "f.txt")


def test_parse_keeps_percent_sequences_literal(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "a%20b.zip", {"c%2Fd.txt": b"x"})
    assert parse_panel_zip_path(f"{archive}/c%2Fd.txt") == (str(archive), "c%2Fd.txt")


def test_parse_normalizes_member_path(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "a.zip", {"f.txt": b"x"})
    assert parse_panel_zip_path(f"{archive}/./dir/../f.txt") == (str(archive), "f.txt")


def test_parse_ignores_directories_and_missing_files_named_zip(tmp_path: Path) -> None:
    (tmp_path / "folder.zip").mkdir()
    assert parse_panel_zip_path(f"{tmp_path}/folder.zip/f.txt") is None
    assert parse_panel_zip_path(f"{tmp_path}/missing.zip/f.txt") is None
    assert parse_panel_zip_path(f"{tmp_path}/plain.txt") is None


def test_parse_picks_outermost_existing_archive(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "outer.zip", {"inner.zip": b"not opened"})
    assert parse_panel_zip_path(f"{archive}/inner.zip/x") == (str(archive), "inner.zip/x")


# ---------------------------------------------------------------------------
# prepare_zip_filesystem
# ---------------------------------------------------------------------------

def test_prepare_decodes_legacy_gbk_names(tmp_path: Path) -> None:
    """Names stored as raw GBK bytes (no UTF-8 flag) are exposed under their decoded form."""
    decoded = "中文.txt"
    raw = decoded.encode("gbk")
    placeholder = b"Q" * (len(raw) - 4) + b".txt"
    archive = _make_zip(tmp_path / "legacy.zip", {placeholder.decode("ascii"): b"payload"})
    data = archive.read_bytes()
    assert data.count(placeholder) == 2  # local header and central directory
    archive.write_bytes(data.replace(placeholder, raw))

    fs = _open(archive)
    try:
        assert fs.cat_file(decoded) == b"payload"
        assert [Path(p).name for p in fs.ls("", detail=False)] == [decoded]
    finally:
        fs.close()


def test_prepare_keeps_original_header_for_reads(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "a.zip", {"./dir/f.txt": b"data", "dir/": b""})
    fs = _open(archive)
    try:
        assert fs.cat_file("dir/f.txt") == b"data"
        assert fs.isdir("dir")
        assert set(fs.zip.NameToInfo) == {"dir/f.txt", "dir/"}
    finally:
        fs.close()


@pytest.mark.parametrize("name", ["../evil.txt", "a/../../evil.txt", "/abs.txt", "\\abs.txt", "C:\\win.txt"])
def test_prepare_rejects_unsafe_member_names(tmp_path: Path, name: str) -> None:
    archive = _make_zip(tmp_path / "bad.zip", {name: b"x"})
    fs = ZipFileSystem(fo=str(archive))
    try:
        with pytest.raises(PermissionError) as exc:
            prepare_zip_filesystem(fs)
        assert exc.value.errno == errno.EACCES
    finally:
        fs.close()


def test_prepare_rejects_file_and_directory_with_same_name(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "clash.zip", {"a": b"file", "a/": b""})
    fs = ZipFileSystem(fo=str(archive))
    try:
        with pytest.raises(OSError) as exc:
            prepare_zip_filesystem(fs)
        assert exc.value.errno == errno.EINVAL
    finally:
        fs.close()


def test_prepare_rejects_file_used_as_parent(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "parent.zip", {"a": b"file", "a/b.txt": b"child"})
    fs = ZipFileSystem(fo=str(archive))
    try:
        with pytest.raises(OSError) as exc:
            prepare_zip_filesystem(fs)
        assert exc.value.errno == errno.EINVAL
    finally:
        fs.close()


def test_prepare_duplicate_names_resolve_to_first_entry(tmp_path: Path) -> None:
    archive = tmp_path / "dup.zip"
    with pytest.warns(UserWarning, match="Duplicate name"), zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("f.txt", b"first")
        zf.writestr("f.txt", b"second")
    fs = _open(archive)
    try:
        assert fs.cat_file("f.txt") == b"first"
        assert len(fs.zip.filelist) == 1
    finally:
        fs.close()


def test_prepare_skips_root_entry(tmp_path: Path) -> None:
    archive = _make_zip(tmp_path / "root.zip", {"./": b"", "f.txt": b"x"})
    fs = _open(archive)
    try:
        assert set(fs.zip.NameToInfo) == {"f.txt"}
    finally:
        fs.close()


def test_prepare_is_noop_for_writable_filesystem(tmp_path: Path) -> None:
    fs = ZipFileSystem(fo=str(tmp_path / "new.zip"), mode="w")
    try:
        before = fs.zip.filelist
        prepare_zip_filesystem(fs)
        assert fs.zip.filelist is before
    finally:
        fs.close()
