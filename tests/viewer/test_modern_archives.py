"""Zstandard and LZ4 files and tarballs, and RPM packages."""
from __future__ import annotations

import io
import lzma
import os
import sys
import tarfile
from pathlib import Path
from typing import Callable

import pytest

from atbcmder.core.file_type_registry import ContentKind, PanelId, resolve_viewer_panel, sniff_bytes
from atbcmder.ui.universal_viewer.archive_listing import list_archive
from atbcmder.ui.universal_viewer.archive_panel import ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.archive_tree_helper import (
    ArchivePreviewTooLargeError,
    UnsafeArchivePathError,
    extract_archive_members,
    extract_member_for_preview,
)
from atbcmder.ui.universal_viewer.optional_package import MissingPackageError
from atbcmder.ui.universal_viewer.rpm_reader import read_rpm_header
from tests.viewer._loading import wait_loaded
from tests.viewer._packages import FOLDER, LINK, REGULAR, write_rpm

zstandard = pytest.importorskip("zstandard")
lz4_frame = pytest.importorskip("lz4.frame")
COMPRESS: dict[str, Callable[[bytes], bytes]] = {
    ".zst": zstandard.ZstdCompressor().compress, ".lz4": lz4_frame.compress}
FILES = [
    ("/etc/demo", b"", FOLDER),
    ("/etc/demo/main.conf", b"answer = 42\n", REGULAR),
    ("/usr/bin/demo", b"#!/bin/sh\necho hi\n", REGULAR),
    ("/usr/bin/demo-link", b"demo", LINK),
]


def _tar() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in (("docs/readme.txt", b"read me"), ("run.sh", b"true\n" * 400)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.mark.parametrize("name", ["a.tar.zst", "a.tzst", "a.tar.lz4", "a.tlz4", "no-hint.zst", "no-hint.lz4"])
def test_tarballs_are_listed_and_unpacked(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(COMPRESS[".lz4" if "lz4" in name else ".zst"](_tar()))
    assert resolve_viewer_panel(str(path)).panel is PanelId.ARCHIVE
    assert [(entry[0], entry[1]) for entry in list_archive(str(path)).entries] == [
        ("docs/readme.txt", 7), ("run.sh", 2000)]
    _folder, member = extract_member_for_preview(str(path), "docs/readme.txt", temp_dir=str(tmp_path / "one"))
    assert Path(member).read_bytes() == b"read me"
    extract_archive_members(str(path), str(tmp_path / "all"))
    assert (tmp_path / "all" / "run.sh").read_bytes() == b"true\n" * 400
    with pytest.raises(ArchivePreviewTooLargeError):
        extract_member_for_preview(str(path), "run.sh", max_bytes=100)


@pytest.mark.parametrize("extension", [".zst", ".lz4"])
def test_single_files_show_their_real_size(tmp_path, extension):
    path = tmp_path / f"server.log{extension}"
    # Two frames after each other are one file, as ``cat a.zst b.zst`` makes them.
    path.write_bytes(COMPRESS[extension](b"line\n" * 1000) + COMPRESS[extension](b"end\n"))
    entry, = list_archive(str(path)).entries
    assert entry[:3] == ("server.log", 5004, path.stat().st_size)
    _folder, member = extract_member_for_preview(str(path), "server.log")
    assert Path(member).read_bytes().endswith(b"line\nend\n")


@pytest.mark.parametrize("extension", [".zst", ".lz4", ".rpm"])
def test_damaged_files_are_reported(tmp_path, extension):
    path = tmp_path / f"bad{extension}"
    for content in (b"nothing of the kind" * 20, b"x"):
        path.write_bytes(content)
        with pytest.raises(Exception):  # noqa: B017 - each library has its own error
            list_archive(str(path))


def test_magic_numbers_are_known():
    for data in (*(pack(b"x" * 50) for pack in COMPRESS.values()), b"\xed\xab\xee\xdb" + b"\0" * 90):
        assert sniff_bytes(data).kind is ContentKind.ARCHIVE


@pytest.mark.parametrize("compressor, compress", [
    ("zstd", COMPRESS[".zst"]), ("xz", lzma.compress),
    ("lzma", lambda data: lzma.compress(data, lzma.FORMAT_ALONE)),
])
def test_rpm_files_can_be_opened_and_unpacked(tmp_path, compressor, compress):
    path = write_rpm(tmp_path / "demo.rpm", FILES, compressor=compressor, compress=compress)
    _folder, member = extract_member_for_preview(str(path), "usr/bin/demo")
    assert Path(member).read_bytes() == FILES[2][1]
    with pytest.raises(UnsafeArchivePathError):
        extract_member_for_preview(str(path), "usr/bin/demo-link")
    out = tmp_path / "out"
    extract_archive_members(str(path), str(out))
    assert (out / "etc/demo/main.conf").read_bytes() == FILES[1][1]
    assert os.readlink(out / "usr/bin/demo-link") == "demo"


def test_rpm_cannot_write_outside_the_folder(tmp_path):
    path = write_rpm(tmp_path / "evil.rpm", [
        ("/../../escaped", b"x", REGULAR), ("/usr/link", b"/etc/passwd", LINK)])
    with pytest.raises(UnsafeArchivePathError):
        extract_archive_members(str(path), str(tmp_path / "a" / "b"))
    assert not (tmp_path / "escaped").exists()


def test_rpm_contents_come_from_the_header(qapp, tmp_path):
    path = write_rpm(tmp_path / "demo.rpm", FILES)
    path.write_bytes(path.read_bytes()[:-40])  # an incomplete download still lists its files
    panel = ArchiveInspectorPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert [entry[0] for entry in panel._entries] == [name[1:] for name, _data, _mode in FILES]
    assert panel._entries[0][5] and not panel._entries[1][5]
    card = panel.package_card.cards[0]
    values = [fact.value for fact in card.facts]
    assert card.title == "demo" and "1.2-3.fc40" in values and "MIT" in values and "4.0 KB" in values
    assert "libc, python3" in values  # features of rpm itself and file names are left out
    assert "A demo\nShows things.\nMany." in values
    assert not panel._can_browse()
    panel.cleanup()


def test_damaged_rpm_header_is_not_trusted(tmp_path):
    path = write_rpm(tmp_path / "demo.rpm", FILES)
    data = bytearray(path.read_bytes())
    start = data.index(b"\x8e\xad\xe8", 100)
    for position in range(start, min(len(data), start + 400), 3):
        broken = bytearray(data)
        broken[position] ^= 0xFF
        path.write_bytes(broken)
        try:
            read_rpm_header(str(path)).files()
        except ValueError:
            continue


def test_missing_library_is_named(qapp, tmp_path, monkeypatch):
    path = tmp_path / "a.zst"
    path.write_bytes(COMPRESS[".zst"](b"data"))
    monkeypatch.setitem(sys.modules, "zstandard", None)
    with pytest.raises(MissingPackageError):
        list_archive(str(path))
    panel = ArchiveInspectorPanel()
    panel.load(str(path))
    wait_loaded(panel)
    assert "zstandard" in panel.error_label.text()
    panel.cleanup()
