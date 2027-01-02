"""Regression tests for F3/F4 viewer and editor memory release and cycle breaking."""
from __future__ import annotations

import math
import struct
import wave
import weakref
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
from PySide6.QtGui import QColor, QImage, QPainter, QPdfWriter, QPageSize
from PySide6.QtWidgets import QApplication, QMainWindow
from pytestqt.qtbot import QtBot
from shiboken6 import isValid
from tests.viewer._loading import wait_loaded


def _drain_deletions() -> None:
    QThreadPool.globalInstance().waitForDone(2000)
    for _ in range(6):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()


def _write_wav(path: Path, duration_s: float = 0.2, rate: int = 8000) -> Path:
    n_frames = int(duration_s * rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        samples = [
            int(12000 * math.sin(2.0 * math.pi * 440.0 * i / rate))
            for i in range(n_frames)
        ]
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return path


def _write_pdf(path: Path, label: str = "Page 1") -> Path:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter(writer)
    painter.fillRect(0, 0, 400, 400, QColor("white"))
    painter.drawText(40, 80, label)
    painter.end()
    return path


def test_media_panel_worker_lifecycle_snapshot_and_no_cycles(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    from atbcmder.ui.universal_viewer.media_panel import MediaPanel

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"")
    audio = _write_wav(tmp_path / "tone.wav")

    panel = MediaPanel()
    qtbot.addWidget(panel)

    # Audio mode skips converter thread and detaches video sink
    panel.load(str(audio))
    wait_loaded(panel)
    assert panel.video_container.video_widget._converter is None
    assert panel.player.videoSink() is None

    # Video mode starts converter worker and connects sink
    panel.load(str(video))
    wait_loaded(panel)
    vw = panel.video_container.video_widget
    assert vw._converter is not None
    assert vw._converter.isRunning()
    assert panel.player.videoSink() is vw.videoSink()

    # _current_frame_image uses worker-produced QImage (never GUI-thread QVideoFrame.toImage)
    sample = QImage(32, 24, QImage.Format.Format_ARGB32)
    sample.fill(QColor("red"))
    vw._on_frame_image(sample)
    monkeypatch.setattr(vw, "grab", lambda: (_ for _ in ()).throw(AssertionError("grab not expected")))
    snap = panel._current_frame_image()
    assert not snap.isNull()
    assert snap.size() == sample.size()

    panel.cleanup()
    assert vw._converter is None
    assert panel.player.videoSink() is None
    assert panel.player.audioOutput() is None
    assert panel.player.source().isEmpty()
    assert vw.current_image().isNull()

    # Mounted in UniversalViewerDialog: closing breaks cycles without gc.collect()
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    viewer = UniversalViewerDialog(str(video), parent=owner)
    MainWindow._show_viewer(owner, viewer)
    hosted_panel = viewer.stack.currentWidget()
    vref = weakref.ref(viewer)
    pref = weakref.ref(hosted_panel)
    assert viewer.close()
    del viewer, hosted_panel
    _drain_deletions()
    assert vref() is None
    assert pref() is None


def test_audio_player_dialog_teardown_avoids_deadlock_and_clears_caches(
    qtbot: QtBot, tmp_path: Path,
) -> None:
    from atbcmder.ui.audio_player_dialog import AudioPlayerDialog

    wav = _write_wav(tmp_path / "song.wav", duration_s=0.4)
    owner = QMainWindow()
    qtbot.addWidget(owner)

    dlg = AudioPlayerDialog([str(wav)], 0, parent=owner)
    dlg._metadata_cache[str(wav)] = ("Song", "Artist", "Album", b"\x00" * 16)
    dlg.show()
    QCoreApplication.processEvents()

    dref = weakref.ref(dlg)
    assert dlg.close()
    assert dlg._player_released is True
    assert dlg.player.source().isEmpty()
    assert len(dlg._metadata_cache) == 0
    assert dlg._metadata_cache.art_bytes == 0
    del dlg
    _drain_deletions()
    assert dref() is None or not isValid(dref())


def test_pdf_panel_cleanup_detaches_and_reload_reattaches(
    qtbot: QtBot, tmp_path: Path,
) -> None:
    from atbcmder.ui.universal_viewer.pdf_panel import PdfPanel, QTPDF_AVAILABLE

    if not QTPDF_AVAILABLE:
        pytest.skip("PySide6.QtPdf not available")

    pdf1 = _write_pdf(tmp_path / "one.pdf", "First")
    pdf2 = _write_pdf(tmp_path / "two.pdf", "Second")

    panel = PdfPanel()
    qtbot.addWidget(panel)
    panel.load(str(pdf1))
    wait_loaded(panel)
    assert panel.doc is not None
    assert panel.doc.pageCount() == 1
    assert panel.view.document() is panel.doc

    panel.cleanup()
    assert panel.view.document() is None
    assert panel.view_right.document() is None
    assert panel.search_model.document() is None
    assert panel.link_model.document() is None
    assert panel.bookmark_model.document() is None
    assert panel.doc.pageCount() == 0

    # Reloading another PDF on the same panel re-attaches views and models cleanly
    panel.load(str(pdf2))
    wait_loaded(panel)
    assert panel.doc.pageCount() == 1
    assert panel.view.document() is panel.doc
    assert panel.view_right.document() is panel.doc
    assert panel.search_model.document() is panel.doc
    assert panel.link_model.document() is panel.doc
    assert panel.bookmark_model.document() is panel.doc
    panel.cleanup()


def test_epub_panel_cleanup_clears_model_and_reader_state(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from atbcmder.ui.universal_viewer import epub_panel as ep_mod
    from atbcmder.ui.universal_viewer.epub_panel import EpubPanel, SimpleEpubPanel, WEBENGINE_AVAILABLE

    book = MagicMock()
    book.get_metadata.side_effect = lambda dc, key: {
        ("DC", "title"): [("Test Book", {})],
        ("DC", "creator"): [("Author", {})],
        ("DC", "language"): [("en", {})],
        ("DC", "date"): [("2026", {})],
    }.get((dc, key), [])
    item = MagicMock()
    item.title = "Ch1"
    item.file_name = "c1.xhtml"
    item.get_content.return_value = b"<h1>Chapter 1</h1><p>Hello</p>"
    item.media_type = "application/xhtml+xml"
    link = MagicMock()
    link.title = "Ch1"
    link.href = "c1.xhtml"
    book.spine = [("id_0", True)]
    book.get_item_with_id.side_effect = lambda item_id: item if item_id == "id_0" else None
    book.get_item_with_href.return_value = None
    book.get_items.return_value = [item]
    book.toc = [link]

    monkeypatch.setattr(ep_mod, "EBOOK_AVAILABLE", True)
    monkeypatch.setattr(ep_mod, "epub", SimpleNamespace(read_epub=lambda _p: book), raising=False)

    book_path = tmp_path / "sample.epub"
    book_path.write_bytes(b"PK-EPUB")

    simple = SimpleEpubPanel()
    qtbot.addWidget(simple)
    simple.async_chapter_load = False
    simple.load(str(book_path))
    assert simple.model.book is book
    assert simple.toc_model.rowCount() == 1

    simple.cleanup()
    assert simple.model.book is None
    assert simple.model.spine == []
    assert simple.toc_model.rowCount() == 0
    assert simple.text_browser.toPlainText() == ""

    if WEBENGINE_AVAILABLE:
        web_panel = EpubPanel()
        qtbot.addWidget(web_panel)
        web_panel.load(str(book_path))
        wait_loaded(web_panel)
        assert web_panel.model.book is book
        assert web_panel.profile is not None
        web_panel.cleanup()
        assert web_panel.model.book is None
        assert web_panel.model.spine == []
        assert web_panel.toc_model.rowCount() == 0
        assert web_panel.profile is None
        assert web_panel.scheme_handler is None


def test_markdown_and_editor_have_no_reference_cycles_on_close(
    qtbot: QtBot, tmp_path: Path,
) -> None:
    from atbcmder.ui.editor.window import EditorWindow
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

    md = tmp_path / "readme.md"
    md.write_text("# Heading\n\nBody\n", encoding="utf-8")
    txt = tmp_path / "code.py"
    txt.write_text("x = 1\n", encoding="utf-8")

    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    owner._open_editors = []

    viewer = UniversalViewerDialog(str(md), parent=owner)
    MainWindow._show_viewer(owner, viewer)
    md_panel = viewer.stack.currentWidget()
    vref = weakref.ref(viewer)
    pref = weakref.ref(md_panel)
    assert viewer.close()
    del viewer, md_panel
    _drain_deletions()
    assert vref() is None
    assert pref() is None

    editor = EditorWindow(str(txt), parent=owner)
    MainWindow._show_editor(owner, editor)
    code_ed = editor.code_editor
    eref = weakref.ref(editor)
    cref = weakref.ref(code_ed)
    assert editor.close()
    del editor, code_ed
    _drain_deletions()
    assert eref() is None
    assert cref() is None


def test_memory_reclaim_coordinator_fast_allocator_relief(
    qapp: QApplication, qtbot: QtBot,
) -> None:
    from atbcmder.core.memory_reclaim import MemoryReclaimCoordinator, ReclaimReason
    from atbcmder.platform.macos_memory import MemoryCompactionReport

    relief_calls: list[int] = []
    full_gc_calls: list[int] = []

    coord = MemoryReclaimCoordinator(
        qapp,
        collector=lambda: (
            full_gc_calls.append(1),
            MemoryCompactionReport(0, 1.0, True, 0, 0.5),
        )[1],
        sampler=lambda: 1024,
        allocator_reliever=lambda: (relief_calls.append(1), 4096)[1],
        allocator_delay_ms=15,
    )
    try:
        # Rapid closes coalesce into one fast relief flush
        coord.request_reclaim(ReclaimReason.VIEWER_CLOSED)
        coord.request_reclaim(ReclaimReason.EDITOR_CLOSED)
        qtbot.waitUntil(lambda: len(relief_calls) == 1, timeout=1000)
        assert not full_gc_calls
        assert coord.history == ()

        # suspend() defers fast relief until exited
        with coord.suspend():
            coord.request_reclaim(ReclaimReason.VIEWER_CLOSED)
            assert len(relief_calls) == 1
        qtbot.waitUntil(lambda: len(relief_calls) == 2, timeout=1000)

        # stop() cancels pending relief
        coord.request_reclaim(ReclaimReason.VIEWER_CLOSED)
        coord.stop()
        coord._flush_allocator_relief()
        assert len(relief_calls) == 2
    finally:
        coord.stop()
        coord.deleteLater()
        _drain_deletions()
