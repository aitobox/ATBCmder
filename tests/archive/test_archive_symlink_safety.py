"""Regression tests for #164: archive symlink extraction safety (7z and ZIP)."""
from __future__ import annotations

import os
import stat
import zipfile

import pytest

from atbcmder.core.archive_drivers import ArchiveMember, SevenZipDriver, ZipDriver


def _make_7z(tmp_path, links: dict[str, str], files: dict[str, bytes]):
    py7zr = pytest.importorskip("py7zr")
    src = tmp_path / "src"
    src.mkdir()
    (src / "inner").mkdir()
    arc = tmp_path / "a.7z"
    with py7zr.SevenZipFile(str(arc), "w") as z:
        for name, target in links.items():
            link = src / name
            link.symlink_to(target)
            z.write(str(link), name)
        for name, data in files.items():
            z.writestr(data, name)
    return arc


def _extract_7z(arc, dest, names=None):
    drv = SevenZipDriver(str(arc), "r")
    try:
        members = drv.get_members()
        if names is not None:
            members = [m for m in members if m.name in names]
        drv.extract_members(members, str(dest))
    finally:
        drv.close()


def test_7z_member_through_archive_symlink_dir_is_rejected(tmp_path):
    arc = _make_7z(tmp_path, {"sub": ".."}, {"sub/escape.txt": b"PWN"})
    dest = tmp_path / "out" / "d"
    dest.mkdir(parents=True)
    with pytest.raises(PermissionError):
        _extract_7z(arc, dest)
    assert not (tmp_path / "out" / "escape.txt").exists()
    assert os.listdir(dest) == []


def test_7z_member_through_archive_symlink_rejected_even_if_link_not_selected(tmp_path):
    arc = _make_7z(tmp_path, {"sub": ".."}, {"sub/escape.txt": b"PWN"})
    dest = tmp_path / "out" / "d"
    dest.mkdir(parents=True)
    with pytest.raises(PermissionError):
        _extract_7z(arc, dest, names={"sub/escape.txt"})
    assert not (tmp_path / "out" / "escape.txt").exists()


def test_7z_escaping_symlinks_are_skipped_and_safe_entries_extracted(tmp_path):
    arc = _make_7z(
        tmp_path,
        {"up": "..", "abs": "/etc", "ok": "inner"},
        {"inner/x.txt": b"in", "plain.txt": b"hello"},
    )
    dest = tmp_path / "out"
    dest.mkdir()
    _extract_7z(arc, dest)
    assert not os.path.lexists(dest / "up")
    assert not os.path.lexists(dest / "abs")
    assert os.readlink(dest / "ok") == "inner"
    assert (dest / "inner" / "x.txt").read_bytes() == b"in"
    assert (dest / "plain.txt").read_bytes() == b"hello"


def _zip_with_symlink(tmp_path, name: str, target: str):
    arc = tmp_path / "l.zip"
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(arc, "w") as z:
        z.writestr(info, target)
    return arc


def _extract_zip(arc, dest):
    drv = ZipDriver(str(arc), "r")
    try:
        for m in drv.get_members():
            drv.extract_member(m, str(dest))
    finally:
        drv.close()


def test_zip_symlink_over_non_empty_directory_is_skipped_without_data_loss(tmp_path):
    arc = _zip_with_symlink(tmp_path, "link", "target.txt")
    dest = tmp_path / "out"
    (dest / "link" / "nested").mkdir(parents=True)
    (dest / "link" / "nested" / "f.txt").write_text("old")
    _extract_zip(arc, dest)  # must not raise IsADirectoryError
    assert not os.path.islink(dest / "link")
    assert (dest / "link" / "nested" / "f.txt").read_text() == "old"


def test_zip_symlink_over_empty_directory_replaces_it(tmp_path):
    arc = _zip_with_symlink(tmp_path, "link", "target.txt")
    dest = tmp_path / "out"
    (dest / "link").mkdir(parents=True)
    _extract_zip(arc, dest)
    assert os.readlink(dest / "link") == "target.txt"


def test_zip_symlink_over_existing_file_replaces_it(tmp_path):
    arc = _zip_with_symlink(tmp_path, "link", "target.txt")
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "link").write_text("old")
    _extract_zip(arc, dest)
    assert os.readlink(dest / "link") == "target.txt"


def test_zip_symlink_over_dest_root_itself_is_refused(tmp_path):
    """A member that normalizes to the destination root must never rmtree it."""
    arc = _zip_with_symlink(tmp_path, "link", "x")
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "keep.txt").write_text("keep")
    drv = ZipDriver(str(arc), "r")
    try:
        member = drv.get_members()[0]
        member = ArchiveMember(name="./", size=0, is_dir=False, original_obj=member.original_obj)
        with pytest.raises(OSError):
            drv.extract_member(member, str(dest))
    finally:
        drv.close()
    assert (dest / "keep.txt").read_text() == "keep"
