"""Downscaled thumbnail decode, capped TextDiffer split and streamed mdfind (#390)."""

from __future__ import annotations

import io
import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtGui import QColor, QImage

from atbcmder.core.differ import TextDiffer
from atbcmder.core.semantic_filter import MDFindRunner, SemanticFilterError
from atbcmder.core.thumbnail_manager import ThumbnailManager


# --- ThumbnailManager._generate_image ---------------------------------------

def test_jpeg_thumbnail_uses_draft(tmp_path):
    PIL = pytest.importorskip("PIL.Image")
    path = tmp_path / "big.jpg"
    PIL.new("RGB", (2400, 1600), "red").save(path, "JPEG")

    from PIL import JpegImagePlugin

    drafts: list = []
    real_draft = JpegImagePlugin.JpegImageFile.draft

    def spy(self, mode, size):
        drafts.append((mode, size))
        return real_draft(self, mode, size)

    with patch.object(JpegImagePlugin.JpegImageFile, "draft", spy):
        img = ThumbnailManager._generate_image(str(path), 128)
    assert img is not None and max(img.width(), img.height()) == 128
    assert drafts[0] == ("RGB", (256, 256))


def test_svg_skips_pil(tmp_path):
    path = tmp_path / "pic.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200">'
                    '<rect width="400" height="200" fill="blue"/></svg>')
    with patch("PIL.Image.open", side_effect=AssertionError("PIL must not open SVG")):
        img = ThumbnailManager._generate_image(str(path), 100)
    if img is not None:  # svg image plugin present
        assert (img.width(), img.height()) == (100, 50)


def test_qt_fallback_decodes_at_scaled_size(tmp_path):
    path = tmp_path / "wide.png"
    src = QImage(800, 400, QImage.Format.Format_RGB32)
    src.fill(QColor("green"))
    src.save(str(path))
    with patch("PIL.Image.open", side_effect=OSError("force fallback")):
        img = ThumbnailManager._generate_image(str(path), 64)
    assert img is not None
    assert (img.width(), img.height()) == (64, 32)


def test_oversized_header_is_refused(tmp_path, monkeypatch):
    from atbcmder.core import thumbnail_manager

    PIL = pytest.importorskip("PIL.Image")
    path = tmp_path / "huge.png"
    PIL.new("RGB", (300, 300), "red").save(path)
    monkeypatch.setattr(thumbnail_manager, "_MAX_SOURCE_PIXELS", 10_000)
    assert ThumbnailManager._generate_image(str(path), 64) is None


# --- TextDiffer --------------------------------------------------------------

@pytest.mark.parametrize("count,final_nl", [(5, True), (5, False), (6, True), (6, False),
                                            (7, True), (7, False), (50, True), (50, False)])
def test_read_file_info_truncation_matches_full_split(tmp_path, monkeypatch, count, final_nl):
    monkeypatch.setattr(TextDiffer, "MAX_DIFF_LINES", 6)
    body = "\n".join(f"line{i}" for i in range(count)) + ("\n" if final_nl else "")
    path = tmp_path / "f.txt"
    path.write_text(body)
    info = TextDiffer.read_file_info(str(path))

    expected = [f"line{i}" for i in range(count)]
    if count > 6:
        assert info.is_truncated
        assert info.lines[:6] == expected[:6] and len(info.lines) == 7
    else:
        assert not info.is_truncated
        assert info.lines == expected
    assert info.final_newline is final_nl


def test_filter_lines_fast_path_reuses_list():
    differ = TextDiffer()
    lines = ["a", " b ", ""]
    result, index_map = differ._filter_lines(lines)
    assert result is lines
    assert index_map == [0, 1, 2]

    filtered, fmap = TextDiffer(ignore_whitespace=True, ignore_blank=True)._filter_lines(lines)
    assert filtered == ["a", "b"] and fmap == [0, 1]


# --- MDFindRunner ------------------------------------------------------------

def _python_lines_cmd(n: int) -> list[str]:
    return [sys.executable, "-c",
            f"import sys,time\nfor i in range({n}): print('/p/%d' % i, flush=True)\ntime.sleep(30)"]


def test_mdfind_stops_process_at_max_results():
    runner = MDFindRunner(platform_name="darwin")
    real_popen = subprocess.Popen
    procs: list = []

    def fake_popen(args, **kwargs):
        p = real_popen(_python_lines_cmd(50), **kwargs)
        procs.append(p)
        return p

    with patch("atbcmder.core.semantic_filter.subprocess.Popen", side_effect=fake_popen):
        paths = runner.search("q", None, max_results=10, timeout_seconds=20)
    assert paths == [f"/p/{i}" for i in range(10)]
    assert procs[0].poll() is not None  # killed and reaped, not left sleeping


def test_mdfind_streams_and_dedupes_until_eof():
    proc = MagicMock()
    proc.stdout = io.StringIO("/a\n/a\nrelative\n/b\n")
    proc.returncode = 0
    proc.communicate.return_value = ("", "")
    with patch("atbcmder.core.semantic_filter.subprocess.Popen", return_value=proc):
        assert MDFindRunner(platform_name="darwin").search("q", None) == ["/a", "/b"]
    proc.kill.assert_not_called()


def test_mdfind_cancel_kills_streaming_process():
    runner = MDFindRunner(platform_name="darwin")
    real_popen = subprocess.Popen
    procs: list = []

    def fake_popen(args, **kwargs):
        p = real_popen(_python_lines_cmd(3), **kwargs)
        procs.append(p)
        return p

    calls = {"n": 0}

    def cancelled() -> bool:
        calls["n"] += 1
        return calls["n"] > 3

    with patch("atbcmder.core.semantic_filter.subprocess.Popen", side_effect=fake_popen):
        with pytest.raises(SemanticFilterError):
            runner.search("q", None, cancelled=cancelled, timeout_seconds=20)
    assert procs[0].poll() is not None
