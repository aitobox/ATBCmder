"""Warm panel pool, neighbour prefetching and poster-first media in the viewer hosts."""
from __future__ import annotations

import json
import os
import struct

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication, QWidget
from shiboken6 import isValid

from atbcmder.core.memory_reclaim import get_memory_reclaim_coordinator
from atbcmder.core.video_header import read_video_info
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer import media_poster
from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.image_decoder import ImageDecodeResult
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.image_prefetch import DecodeRequest, NeighborImageCache
from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
from atbcmder.ui.universal_viewer.media_panel import MediaPanel
from atbcmder.ui.universal_viewer.panel_pool import PanelPool
from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel
from atbcmder.ui.universal_viewer.pdf_prerender import PdfPagePrerenderer, page_rect
from atbcmder.ui.universal_viewer.text_panel import TextPanel
from tests.viewer._loading import wait_loaded


def _image(path, color: Qt.GlobalColor, size: int = 64) -> str:
    image = QImage(size, size, QImage.Format.Format_RGB32)
    image.fill(color)
    assert image.save(str(path))
    return str(path)


def _box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", len(body) + 8, kind) + body


def _mp4(path, *, seconds: int = 90) -> str:
    """A header-only MP4 with one H.264 track of 1280 × 720."""
    mvhd = _box(b"mvhd", struct.pack(">IIIII", 0, 0, 0, 1000, seconds * 1000) + bytes(80))
    matrix = struct.pack(">9i", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    tkhd = _box(b"tkhd", bytes(40) + matrix + struct.pack(">II", 1280 << 16, 720 << 16))
    stsd = _box(b"stsd", struct.pack(">II", 0, 1) + _box(b"avc1", bytes(78)))
    mdia = _box(b"mdia", _box(b"hdlr", bytes(8) + b"vide" + bytes(12)) + _box(b"minf", _box(b"stbl", stsd)))
    path.write_bytes(_box(b"ftyp", b"isom" + bytes(4)) + _box(b"moov", mvhd + _box(b"trak", tkhd + mdia)))
    return str(path)


def _pdf(path, pages: int) -> str:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A5))
    painter = QPainter(writer)
    for page in range(pages):
        if page:
            writer.newPage()
        painter.fillRect(0, 0, 4000, 4000, [Qt.GlobalColor.red, Qt.GlobalColor.green, Qt.GlobalColor.blue][page % 3])
    painter.end()
    return str(path)


@pytest.fixture
def files(tmp_path) -> dict[str, str]:
    (tmp_path / "a.md").write_text("# Alpha\n\nfirst words", encoding="utf-8")
    (tmp_path / "b.md").write_text("# Beta\n\nsecond words", encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps({"key": "value"}), encoding="utf-8")
    (tmp_path / "d.txt").write_text("plain text", encoding="utf-8")
    return {
        "red": _image(tmp_path / "1.png", Qt.GlobalColor.red),
        "blue": _image(tmp_path / "2.png", Qt.GlobalColor.blue),
        "a": str(tmp_path / "a.md"), "b": str(tmp_path / "b.md"),
        "json": str(tmp_path / "c.json"), "txt": str(tmp_path / "d.txt"),
    }


@pytest.fixture
def viewer(qtbot, files):
    dialog = UniversalViewerDialog(files["red"])
    dialog.show()
    qtbot.waitUntil(lambda: dialog._current_panel().is_loaded)
    yield dialog
    if isValid(dialog):
        dialog.close()


@pytest.fixture
def quick_view(qtbot):
    container = QuickViewContainer()
    qtbot.addWidget(container)
    container.show()
    yield container
    container.cleanup()


class _Light(BaseViewerPanel):
    REUSABLE = True

    def load(self, filepath: str) -> None:
        self._is_loaded = True


class _Heavy(_Light):
    REUSABLE = False


class _Other(_Light):
    pass


# ---------------------------------------------------------------------------
# Pool
# ---------------------------------------------------------------------------

def test_pool_evicts_the_least_recently_used_panel(qtbot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    pool = PanelPool(host, capacity=1)
    first, second = _Light(host), _Other(host)
    first.load("x")
    assert pool.retire(first) and not first.is_loaded
    assert pool.retire(second)
    assert pool.panels() == [second]
    qtbot.waitUntil(lambda: not isValid(first))
    assert pool.take(_Light) is None
    assert pool.take(_Other) is second and pool.panels() == []


def test_pool_releases_panels_that_do_not_opt_in_or_fail_to_reset(qtbot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    pool = PanelPool(host)
    heavy, broken = _Heavy(host), _Light(host)
    broken.prepare_reuse = lambda: 1 / 0
    assert not pool.retire(heavy) and not pool.retire(broken)
    qtbot.waitUntil(lambda: not isValid(heavy) and not isValid(broken))


def test_heavy_panels_are_never_pooled() -> None:
    from atbcmder.ui.universal_viewer.epub_panel import EpubPanel
    from atbcmder.ui.universal_viewer.office_panel import OfficeViewerPanel
    for panel_cls in (EpubPanel, OfficeViewerPanel, MediaPanel):
        assert not panel_cls.REUSABLE
    for panel_cls in (TextPanel, ImagePanel, MarkdownPanel, DataPanel):
        assert panel_cls.REUSABLE


# ---------------------------------------------------------------------------
# Hosts
# ---------------------------------------------------------------------------

def test_viewer_reuses_panels_without_old_content(qtbot, viewer, files) -> None:
    image_panel = viewer._current_panel()
    viewer.open_file(files["a"])
    markdown_panel = viewer._current_panel()
    wait_loaded(markdown_panel)
    markdown_panel.show_search_bar()
    markdown_panel.search_bar.search_input.setText("first")
    viewer.open_file(files["blue"])
    assert viewer._current_panel() is image_panel
    assert image_panel.view.source_image().pixelColor(5, 5) == Qt.GlobalColor.blue
    assert markdown_panel.browser.toPlainText() == "" and not markdown_panel.is_loading

    viewer.open_file(files["b"])
    assert viewer._current_panel() is markdown_panel
    wait_loaded(markdown_panel)
    assert "second words" in markdown_panel.browser.toPlainText()
    assert "first words" not in markdown_panel.browser.toPlainText()
    assert markdown_panel.search_bar.search_input.text() == ""
    assert markdown_panel.search_bar.isHidden()


def test_reused_panel_emits_navigation_once(viewer, files, monkeypatch) -> None:
    panel = viewer._current_panel()
    viewer.open_file(files["a"])
    viewer.open_file(files["red"])
    assert viewer._current_panel() is panel
    opened: list[str] = []
    monkeypatch.setattr(viewer, "open_file", lambda path: opened.append(path) or True)
    panel.request_next_file.emit()
    assert len(opened) == 1


def test_parked_worker_result_does_not_come_back(qtbot, viewer, files) -> None:
    viewer.open_file(files["a"])
    markdown_panel = viewer._current_panel()
    viewer.open_file(files["red"])  # leaves while the text is still rendering
    qtbot.wait(150)
    assert markdown_panel.browser.toPlainText() == "" and not markdown_panel.is_loaded


def test_closing_the_viewer_releases_parked_panels(qtbot, viewer, files) -> None:
    panels = [viewer._current_panel()]
    viewer.open_file(files["a"])
    panels.append(viewer._current_panel())
    viewer.close()
    qtbot.waitUntil(lambda: not any(isValid(panel) for panel in panels))


def test_memory_reclaim_empties_the_pools(qtbot, viewer, quick_view, files) -> None:
    viewer.open_file(files["a"])
    for name in ("txt", "red"):
        quick_view.load_file(files[name])
    wait_loaded(quick_view)
    assert viewer._pool.panels() and quick_view._pool.panels()
    assert quick_view._current_viewer_panel._neighbors.byte_size > 0
    coordinator = get_memory_reclaim_coordinator(QApplication.instance())
    coordinator.reclaiming.emit()
    assert not viewer._pool.panels() and not quick_view._pool.panels()
    assert quick_view._current_viewer_panel._neighbors.byte_size == 0
    assert quick_view._current_viewer_panel.is_loaded


def test_quick_view_reuses_panels_and_keeps_them_behind_properties(qtbot, quick_view, files, tmp_path) -> None:
    quick_view.load_file(files["a"])
    markdown_panel = quick_view._current_viewer_panel
    wait_loaded(quick_view)
    quick_view.load_file(str(tmp_path))
    assert quick_view.stack.currentWidget() is quick_view.properties_widget
    quick_view.load_file(files["b"])
    assert quick_view._current_viewer_panel is markdown_panel
    wait_loaded(quick_view)
    assert "second words" in markdown_panel.browser.toPlainText()
    quick_view.cleanup()
    qtbot.waitUntil(lambda: not isValid(markdown_panel))


# ---------------------------------------------------------------------------
# Image neighbours
# ---------------------------------------------------------------------------

def test_viewer_decodes_neighbours_and_shows_them_from_memory(qtbot, viewer, files, monkeypatch) -> None:
    panel = viewer._current_panel()
    request = panel._decode_request(files["blue"])
    qtbot.waitUntil(lambda: panel._neighbors.get(request) is not None, timeout=5000)
    from atbcmder.ui.universal_viewer import image_panel
    monkeypatch.setattr(image_panel, "decode_image_page", lambda *a, **k: pytest.fail("decoded again"))
    viewer.navigate_next_file()
    assert viewer.filepath == files["blue"]
    assert panel.view.source_image().pixelColor(5, 5) == Qt.GlobalColor.blue


def test_changed_neighbour_is_decoded_again(qtbot, files) -> None:
    cache = NeighborImageCache(byte_budget=1 << 20, max_file_size=1 << 20)
    request = DecodeRequest(files["blue"])
    cache.prefetch(request)
    qtbot.waitUntil(lambda: cache.get(request) is not None)
    _image(files["blue"], Qt.GlobalColor.green, size=32)
    os.utime(files["blue"], ns=(1, 1))
    assert cache.get(request) is None and cache.byte_size == 0


def test_image_cache_stays_within_its_budget(files) -> None:
    cache = NeighborImageCache(byte_budget=64 * 64 * 4, max_file_size=1 << 20)
    for name in ("red", "blue"):
        cache.put(DecodeRequest(files[name]), ImageDecodeResult(files[name], image=QImage(files[name])))
    assert cache.get(DecodeRequest(files["red"])) is None
    assert cache.get(DecodeRequest(files["blue"])) is not None
    assert cache.byte_size == 64 * 64 * 4
    cache.put(DecodeRequest(files["red"]), ImageDecodeResult(files["red"], image=QImage(200, 200, QImage.Format.Format_RGB32)))
    assert cache.byte_size == 64 * 64 * 4  # larger than the whole budget: not kept


def test_loading_cancels_queued_neighbours(qtbot, files) -> None:
    panel = ImagePanel()
    qtbot.addWidget(panel)
    panel.prefetch_neighbor(files["blue"])
    panel.prefetch_neighbor(files["red"])
    panel.load(files["red"])
    assert not panel._neighbors.is_running and not panel._neighbors._queue
    panel.cleanup()
    assert panel._neighbors.byte_size == 0


# ---------------------------------------------------------------------------
# PDF pages rendered ahead
# ---------------------------------------------------------------------------

@pytest.fixture
def pdf_panel(qtbot, tmp_path):
    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.resize(700, 600)
    panel.show()
    panel.load(_pdf(tmp_path / "doc.pdf", 6))
    wait_loaded(panel)
    yield panel
    panel.cleanup()


@pytest.mark.parametrize("single", [False, True])
def test_pdf_neighbour_pages_cover_a_flip(qtbot, pdf_panel, single) -> None:
    if single:
        pdf_panel.toggle_page_mode_btn.setChecked(True)
        pdf_panel._toggle_page_mode()
    cover, cache = pdf_panel._covers[0], pdf_panel._page_cache
    pdf_panel._schedule_prerender()
    qtbot.waitUntil(lambda: cache.image(1, cover.target_size(1)) is not None, timeout=5000)
    pdf_panel._nav_next()
    assert cover.isVisible() and cover._page == 1
    rect = page_rect(pdf_panel.view, pdf_panel.doc, 1)
    middle = pdf_panel.view.viewport().rect().intersected(rect).center()
    covered = pdf_panel.view.viewport().grab().toImage()
    ratio = covered.devicePixelRatio()
    assert covered.pixelColor(middle * ratio).green() > 200
    cover.dismiss()
    qtbot.waitUntil(lambda: pdf_panel.view.viewport().grab().toImage() == covered, timeout=5000)


def test_pdf_requests_replace_pages_that_have_not_started(qtbot, pdf_panel) -> None:
    cache = PdfPagePrerenderer(pdf_panel)
    cache.set_document(pdf_panel.doc)
    size = QSize(60, 80)
    cache.request([(0, size), (1, size), (2, size)])
    cache.request([(5, size)])
    qtbot.waitUntil(lambda: cache.image(5, size) is not None, timeout=5000)
    assert not cache.is_running
    assert cache.image(0, size) is not None
    assert cache.image(1, size) is None and cache.image(2, size) is None
    cache.set_document(None)
    assert cache.byte_size == 0


# ---------------------------------------------------------------------------
# Media posters
# ---------------------------------------------------------------------------

def test_video_header_names_the_codec(tmp_path) -> None:
    info = read_video_info(_mp4(tmp_path / "clip.mp4"))
    assert (info.width, info.height, info.duration, info.codec) == (1280, 720, 90.0, "H.264")


def test_quick_view_shows_a_poster_without_a_player(qtbot, quick_view, tmp_path, monkeypatch) -> None:
    still = QImage(32, 18, QImage.Format.Format_RGB32)
    still.fill(Qt.GlobalColor.darkCyan)
    monkeypatch.setattr(media_poster, "_video_frame", lambda path, duration: still)
    first, second = _mp4(tmp_path / "a.mp4"), _mp4(tmp_path / "b.mp4", seconds=61)
    quick_view.load_file(first)
    panel = quick_view._current_viewer_panel
    assert isinstance(panel, MediaPanel) and panel.is_showing_poster
    assert panel.poster.title_label.text() == "a.mp4"
    quick_view.load_file(second)
    assert quick_view._current_viewer_panel is panel
    wait_loaded(quick_view)
    details = panel.poster.details_label.text()
    assert "1280 × 720" in details and "H.264" in details and "01:01" in details
    assert panel.poster.title_label.text() == "b.mp4"
    assert not panel.poster.image_label.pixmap().isNull()
    assert not panel.has_player


def test_play_on_the_poster_starts_a_muted_player(qtbot, quick_view, tmp_path, monkeypatch) -> None:
    from PySide6.QtMultimedia import QMediaPlayer
    played: list[str] = []
    monkeypatch.setattr(QMediaPlayer, "setSource", lambda self, url: None)
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: played.append("play"))
    monkeypatch.setattr(media_poster, "_video_frame", lambda path, duration: None)
    clip = _mp4(tmp_path / "a.mp4")
    quick_view.load_file(clip)
    panel = quick_view._current_viewer_panel
    qtbot.keyClick(panel.poster, Qt.Key.Key_Space)
    assert played == ["play"] and not panel.is_showing_poster
    assert panel.has_player and panel.audio_output.isMuted()
    quick_view.load_file(clip)  # moving on returns to the poster
    assert panel.is_showing_poster and played == ["play"]
