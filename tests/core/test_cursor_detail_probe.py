"""Tests for the cursor detail probe and its localized formatting."""
from __future__ import annotations

import os
import sys
import wave
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from atbcmder.core import cursor_detail_probe as probe_mod
from atbcmder.core.cursor_detail_probe import (
    NO_DETAIL,
    CursorDetailData,
    DetailKind,
    format_cursor_detail,
    format_duration,
    probe_cursor_detail,
)


def _probe(path: Path | str, *, is_dir: bool = False, is_link: bool = False) -> CursorDetailData:
    size = -1 if is_dir or not os.path.exists(path) else os.path.getsize(path)
    return probe_cursor_detail(str(path), is_dir=is_dir, is_link=is_link, size=size)


# -- skipped locations -------------------------------------------------------

@pytest.mark.parametrize("path", ["", "..", "/tmp/..", "vfs:///a.zip/x.txt", "search://Results"])
def test_virtual_paths_are_never_probed(path, monkeypatch) -> None:
    monkeypatch.setattr(probe_mod, "is_network_path", lambda p: pytest.fail("touched the path"))
    assert probe_cursor_detail(path, is_dir=False, is_link=False, size=1) is NO_DETAIL


def test_network_mount_is_skipped(tmp_path, monkeypatch) -> None:
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setattr(probe_mod, "is_network_path", lambda p: True)
    assert _probe(f) is NO_DETAIL
    assert _probe(tmp_path, is_dir=True) is NO_DETAIL


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs FIFOs")
def test_fifo_does_not_block(tmp_path) -> None:
    fifo = tmp_path / "pipe.txt"
    os.mkfifo(fifo)
    assert _probe(fifo) is NO_DETAIL


def test_cloud_placeholder_is_not_read(tmp_path, monkeypatch) -> None:
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setattr(probe_mod, "_is_dataless", lambda st: True)
    assert _probe(f) is NO_DETAIL
    assert _probe(tmp_path, is_dir=True) is NO_DETAIL


def test_missing_file_has_no_detail(tmp_path) -> None:
    assert _probe(tmp_path / "gone.txt") is NO_DETAIL


# -- symlinks ----------------------------------------------------------------

def test_symlink_target_and_broken_flag(tmp_path) -> None:
    (tmp_path / "real.txt").write_text("x")
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.symlink_to("real.txt")
    bad.symlink_to("missing.txt")
    data = _probe(good, is_link=True)
    assert (data.kind, data.link_target, data.link_broken) == (DetailKind.SYMLINK, "real.txt", False)
    assert format_cursor_detail(data) == ("→ real.txt", "", False)
    broken = _probe(bad, is_link=True)
    assert broken.link_broken
    assert format_cursor_detail(broken) == ("→ missing.txt", "Broken link", True)


def test_symlink_to_network_target_is_not_statted(tmp_path, monkeypatch) -> None:
    link = tmp_path / "nas"
    link.symlink_to("/mnt/nas/file")
    monkeypatch.setattr(probe_mod, "is_network_path", lambda p: p.startswith("/mnt/nas"))
    data = _probe(link, is_link=True)
    assert data.link_target == "/mnt/nas/file" and not data.link_broken


# -- folders -----------------------------------------------------------------

def test_directory_counts_direct_entries(tmp_path) -> None:
    assert format_cursor_detail(_probe(tmp_path, is_dir=True))[0] == "Empty folder"
    (tmp_path / "sub").mkdir()
    assert format_cursor_detail(_probe(tmp_path, is_dir=True))[0] == "1 item"
    (tmp_path / "sub" / "nested").write_text("x")
    (tmp_path / ".hidden").write_text("x")
    data = _probe(tmp_path, is_dir=True)
    assert data.item_count == 2
    assert format_cursor_detail(data) == ("2 items", "", False)


def test_directory_scan_is_capped(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(probe_mod, "MAX_DIR_SCAN", 3)
    for i in range(3):
        (tmp_path / str(i)).write_text("")
    assert not _probe(tmp_path, is_dir=True).count_capped
    (tmp_path / "3").write_text("")
    data = _probe(tmp_path, is_dir=True)
    assert data.count_capped and data.item_count == 3
    assert format_cursor_detail(data)[0] == "More than 3 items"


def test_unreadable_directory(tmp_path, monkeypatch) -> None:
    def deny(_path: str) -> None:
        raise PermissionError

    monkeypatch.setattr(probe_mod.os, "scandir", deny)
    monkeypatch.setattr(probe_mod, "_needs_privacy_consent", lambda p: False)
    data = _probe(tmp_path, is_dir=True)
    assert data.access_denied
    assert format_cursor_detail(data) == ("Permission denied", "", False)


def test_privacy_protected_folder_is_not_listed(monkeypatch) -> None:
    from atbcmder.platform import macos_sandbox
    from atbcmder.utils import path_utils

    monkeypatch.setattr(probe_mod.sys, "platform", "darwin")
    monkeypatch.setattr(path_utils, "real_home", lambda: "/Users/me")
    monkeypatch.setattr(macos_sandbox, "has_full_disk_access", lambda: False)
    assert probe_mod._needs_privacy_consent("/Users/me/Documents")
    assert probe_mod._needs_privacy_consent("/Users/me/Library/Containers/com.x")
    assert not probe_mod._needs_privacy_consent("/Users/me/Documents/work")
    assert not probe_mod._needs_privacy_consent("/Users/me/src")
    monkeypatch.setattr(macos_sandbox, "has_full_disk_access", lambda: True)
    assert not probe_mod._needs_privacy_consent("/Users/me/Documents")


# -- images ------------------------------------------------------------------

def test_image_dimensions_without_format_name(tmp_path) -> None:
    f = tmp_path / "a.png"
    Image.new("RGB", (40, 30)).save(f)
    assert format_cursor_detail(_probe(f)) == ("40×30", "", False)


def test_jpeg_orientation_and_camera_exif(tmp_path) -> None:
    f = tmp_path / "a.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    exif.get_ifd(0x8769)[0x829D] = 2.8
    exif.get_ifd(0x8769)[0x8827] = 400
    Image.new("RGB", (40, 30)).save(f, exif=exif)
    assert format_cursor_detail(_probe(f)) == ("30×40", "f/2.8 · ISO 400", False)


def test_animated_gif_frame_count(tmp_path, monkeypatch) -> None:
    f = tmp_path / "a.gif"
    frames = [Image.new("RGB", (8, 8), (i * 60, 0, 0)) for i in range(4)]
    frames[0].save(f, save_all=True, append_images=frames[1:])
    assert format_cursor_detail(_probe(f)) == ("8×8", "4 frames", False)
    monkeypatch.setattr(probe_mod, "MAX_ANIMATION_SIZE", 1)
    assert _probe(f).frame_count == 0


def test_svg_uses_qt_reader(tmp_path, qapp) -> None:
    f = tmp_path / "a.svg"
    f.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="32"/>')
    assert format_cursor_detail(_probe(f))[0] == "64×32"


def test_damaged_and_raw_images_have_no_detail(tmp_path, qapp) -> None:
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nbroken")
    assert _probe(bad) is NO_DETAIL
    raw = tmp_path / "a.nef"
    Image.new("RGB", (16, 12)).save(raw, format="TIFF")
    assert _probe(raw) is NO_DETAIL


# -- audio -------------------------------------------------------------------

def test_wav_duration_bitrate_and_sample_rate(tmp_path) -> None:
    f = tmp_path / "a.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * 16000)
    assert format_cursor_detail(_probe(f)) == ("00:02", "128 kbps · 8 kHz", False)


def test_oversized_audio_is_skipped(tmp_path, monkeypatch) -> None:
    f = tmp_path / "a.mp3"
    f.write_bytes(b"ID3")
    monkeypatch.setattr(probe_mod, "_probe_audio", lambda p: pytest.fail("opened"))
    assert probe_cursor_detail(
        str(f), is_dir=False, is_link=False, size=probe_mod.MAX_AUDIO_SIZE + 1) is NO_DETAIL


# -- archives ----------------------------------------------------------------

@pytest.mark.parametrize("name", ["a.zip", "a.cbz", "a.epub"])
def test_zip_counts_files_and_uncompressed_size(tmp_path, name) -> None:
    f = tmp_path / name
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.mkdir("dir")
        z.writestr("dir/a", b"x" * 2048)
        z.writestr("b", b"y" * 1024)
    assert format_cursor_detail(_probe(f)) == ("2 files", "3.0 KB uncompressed", False)


def test_damaged_zip_has_no_detail(tmp_path) -> None:
    f = tmp_path / "a.zip"
    f.write_bytes(b"PK\x03\x04 nope")
    assert _probe(f) is NO_DETAIL


# -- text --------------------------------------------------------------------

@pytest.mark.parametrize(("name", "data", "expected"), [
    ("a.py", b"one\ntwo\n", ("2 lines", "UTF-8")),
    ("a.py", b"one\ntwo", ("2 lines", "UTF-8")),
    ("a.txt", b"one", ("1 line", "UTF-8")),
    ("a.txt", b"\xef\xbb\xbfone\n", ("1 line", "UTF-8 BOM")),
    ("a.txt", "a\nb\nc".encode("utf-16"), ("3 lines", "UTF-16")),
    ("a.ts", b"export const x: number = 1;\n", ("1 line", "UTF-8")),
    ("Makefile", b"all:\n\techo\n", ("2 lines", "UTF-8")),
    ("noext", b"plain\n", ("1 line", "UTF-8")),
])
def test_text_lines_and_encoding(tmp_path, name, data, expected) -> None:
    f = tmp_path / name
    f.write_bytes(data)
    assert format_cursor_detail(_probe(f)) == (*expected, False)


def test_legacy_encoding_uses_chardet(tmp_path) -> None:
    f = tmp_path / "gbk.txt"
    f.write_bytes(("这是一个用于检测编码的简体中文文本文件。\n" * 20).encode("gbk"))
    data = _probe(f)
    assert data.line_count == 20
    assert data.encoding.startswith("gb")


@pytest.mark.parametrize(("name", "data"), [
    ("a.txt", b"abc\x00\x01\x02def" * 20),
    ("a.bin", b"plain text"),
    ("a.pdf", b"%PDF-1.4"),
    ("empty.txt", b""),
])
def test_non_text_files_have_no_detail(tmp_path, name, data) -> None:
    f = tmp_path / name
    f.write_bytes(data)
    assert _probe(f) is NO_DETAIL


def test_large_text_is_skipped(tmp_path) -> None:
    f = tmp_path / "a.log"
    f.write_bytes(b"x\n" * (probe_mod.MAX_TEXT_SIZE // 2 + 1))
    assert _probe(f) is NO_DETAIL


# -- formatting --------------------------------------------------------------

@pytest.mark.parametrize(("seconds", "text"), [(5, "00:05"), (59.6, "01:00"), (3725, "1:02:05")])
def test_format_duration(seconds, text) -> None:
    assert format_duration(seconds) == text


def test_no_detail_formats_empty() -> None:
    assert format_cursor_detail(NO_DETAIL) == ("", "", False)
