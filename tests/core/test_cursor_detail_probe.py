"""Tests for the cursor detail probe and its localized formatting."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import wave
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from atbcmder.core import cursor_detail_probe as probe_mod
from atbcmder.core import video_header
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


# -- video -------------------------------------------------------------------

def _box(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", len(body) + 8, kind) + body


def _mvhd(timescale: int, duration: int, *, version: int = 0) -> bytes:
    if version:
        return _box(b"mvhd", struct.pack(">I16xIQ", 1 << 24, timescale, duration), bytes(80))
    return _box(b"mvhd", struct.pack(">I8xII", 0, timescale, duration), bytes(80))


def _trak(handler: bytes, width: int, height: int, *, rotated: bool = False, version: int = 0) -> bytes:
    one = 0x10000
    matrix = (0, one, 0, -one, 0, 0, 0, 0, 0x40000000) if rotated else (one, 0, 0, 0, one, 0, 0, 0, 0x40000000)
    head = struct.pack(">I32x", 1 << 24) if version else struct.pack(">I20x", 0)
    tkhd = _box(b"tkhd", head, bytes(16), struct.pack(">9i", *matrix), struct.pack(">II", width << 16, height << 16))
    return _box(b"trak", tkhd, _box(b"mdia", _box(b"mdhd", bytes(24)), _box(b"hdlr", bytes(8), handler, bytes(13))))


def _ebml(element_id: int, body: bytes) -> bytes:
    raw_id = element_id.to_bytes((element_id.bit_length() + 7) // 8, "big")
    return raw_id + (len(body) | (1 << 28)).to_bytes(4, "big") + body


def _mkv() -> bytes:
    info = _ebml(0x1549A966, _ebml(0x2AD7B1, (1_000_000).to_bytes(3, "big")) + _ebml(0x4489, struct.pack(">d", 65_000)))
    audio = _ebml(0xAE, _ebml(0x83, b"\x02"))
    video = _ebml(0xAE, _ebml(0x83, b"\x01") + _ebml(0xE0, _ebml(0xB0, b"\x07\x80") + _ebml(0xBA, b"\x04\x38")))
    segment = info + _ebml(0x1654AE6B, audio + video)
    # A live-muxed segment has an unknown size (all value bits set).
    return _ebml(0x1A45DFA3, b"") + b"\x18\x53\x80\x67\x01" + b"\xff" * 7 + segment


def _avi(frames: int, total: int | None = None) -> bytes:
    avih = struct.pack("<14I", 40_000, 0, 0, 0, frames, 0, 1, 0, 640, 480, 0, 0, 0, 0)
    body = b"hdrl" + b"avih" + struct.pack("<I", len(avih)) + avih
    if total is not None:
        body += b"LIST" + struct.pack("<I", 16) + b"odml" + b"dmlh" + struct.pack("<II", 4, total)
    chunk = b"LIST" + struct.pack("<I", len(body)) + body
    return b"RIFF" + struct.pack("<I", len(chunk) + 4) + b"AVI " + chunk


@pytest.fixture
def no_ffprobe(monkeypatch) -> None:
    monkeypatch.setattr(video_header.shutil, "which", lambda name: None)


_FTYP = _box(b"ftyp", b"isom" + bytes(4))
_AUDIO_TRAK = _trak(b"soun", 0, 0)


@pytest.mark.parametrize(("name", "data", "expected"), [
    ("a.mp4", _FTYP + _box(b"moov", _mvhd(1000, 65_000), _AUDIO_TRAK, _trak(b"vide", 1920, 1080)), "1920×1080 · 01:05"),
    ("late.mov", _FTYP + _box(b"mdat", bytes(5000)) + _box(b"moov", _mvhd(600, 600), _trak(b"vide", 64, 48)), "64×48 · 00:01"),
    ("phone.mp4", _FTYP + _box(b"moov", _mvhd(1, 3725), _trak(b"vide", 1920, 1080, rotated=True)), "1080×1920 · 1:02:05"),
    ("v1.m4v", _box(b"moov", _mvhd(10, 100, version=1), _trak(b"vide", 320, 240, version=1)), "320×240 · 00:10"),
    ("big.3gp", struct.pack(">I4sQ", 1, b"mdat", 16 + 32) + bytes(32) + _box(b"moov", _mvhd(1, 5)), "00:05"),
    ("unknown.mp4", _box(b"moov", _mvhd(1000, 0xFFFFFFFF), _trak(b"vide", 320, 240)), "320×240"),
    ("a.mkv", _mkv(), "1920×1080 · 01:05"),
    ("a.webm", _mkv(), "1920×1080 · 01:05"),
    ("a.avi", _avi(250), "640×480 · 00:10"),
    ("opendml.avi", _avi(250, 1500), "640×480 · 01:00"),
])
def test_video_headers(tmp_path, no_ffprobe, name, data, expected) -> None:
    f = tmp_path / name
    f.write_bytes(data)
    assert format_cursor_detail(_probe(f)) == (expected, "", False)


@pytest.mark.parametrize("name", ["a.mp4", "a.mkv", "a.avi", "a.wmv"])
@pytest.mark.parametrize("data", [
    b"\0", b"\xff" * 64, bytes(4096), b"RIFF\0\0\0\0AVI LIST\xff\xff\xff\xffhdrlavih",
    _box(b"moov", b"\0\0\0\x08mvhd"), _box(b"moov", b"\0\0\0\x01mvhd"), _mkv()[:40],
])
def test_damaged_video_headers_have_no_detail(tmp_path, no_ffprobe, name, data) -> None:
    f = tmp_path / name
    f.write_bytes(data)
    assert _probe(f) is NO_DETAIL


def test_mpeg_ts_is_video_and_typescript_is_text(tmp_path, monkeypatch) -> None:
    calls: list[str] = []

    def fake(path: str) -> video_header.VideoInfo:
        calls.append(path)
        return video_header.VideoInfo(720, 576, 9)

    monkeypatch.setattr(probe_mod, "read_video_info", fake)
    stream, script = tmp_path / "stream.ts", tmp_path / "script.ts"
    stream.write_bytes((b"\x47" + bytes(187)) * 20)
    script.write_text("let a = 1;\n")
    assert _probe(stream).kind is DetailKind.VIDEO
    assert _probe(script).kind is DetailKind.TEXT
    assert calls == [str(stream)]


def _fake_ffprobe(monkeypatch, result: object) -> list[list[str]]:
    commands: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> object:
        assert kwargs["timeout"] == 0.8
        commands.append(command)
        if isinstance(result, Exception):
            raise result
        return subprocess.CompletedProcess(command, 0, stdout=result)

    monkeypatch.setattr(video_header.shutil, "which", lambda name: "/bin/ffprobe")
    monkeypatch.setattr(video_header.subprocess, "run", run)
    return commands


def test_ffprobe_only_runs_when_headers_are_unknown(tmp_path, monkeypatch) -> None:
    report = {"streams": [{"width": 640, "height": 360, "side_data_list": [{"rotation": -90}]}],
              "format": {"duration": "61.2"}}
    commands = _fake_ffprobe(monkeypatch, json.dumps(report).encode())
    known, other = tmp_path / "a.avi", tmp_path / "a.wmv"
    known.write_bytes(_avi(250))
    other.write_bytes(b"x")
    assert _probe(known).duration == 10
    assert commands == []
    assert format_cursor_detail(_probe(other))[0] == "360×640 · 01:01"
    assert commands[0][-1] == str(other)


@pytest.mark.parametrize("result", [
    subprocess.TimeoutExpired("ffprobe", 0.8), OSError("gone"), b"", b"not json", b'{"format": {"duration": "N/A"}}',
])
def test_ffprobe_failures_have_no_detail(tmp_path, monkeypatch, result) -> None:
    _fake_ffprobe(monkeypatch, result)
    f = tmp_path / "a.flv"
    f.write_bytes(b"x")
    assert _probe(f) is NO_DETAIL
