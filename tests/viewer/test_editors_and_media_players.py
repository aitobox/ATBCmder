"""Regression tests for Batch 4 editors, audio/image viewers, diff viewer, and QuickView P1 fixes."""

from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QPointF, Qt, QThread, QThreadPool
from PySide6.QtGui import QColor, QImage
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QGraphicsRectItem, QMessageBox

import atbcmder.ui.diff_viewer as diff_viewer_mod
from atbcmder.core.i18n import change_language, current_language, set_language
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
from atbcmder.ui.diff_viewer import DiffViewerDialog
from atbcmder.ui.editor.window import EditorWindow
from atbcmder.ui.image_editor import CheckerboardScene, ImageEditorDialog, ToolType
from atbcmder.ui.image_viewer import ImageViewerDialog
from atbcmder.ui.quick_view_panel import QuickViewContainer, QuickViewPropertiesWidget


def _restore_theme(was_dark: bool) -> None:
    """Restore ThemeManager light/dark polarity cleanly."""
    ThemeManager.instance().apply("dark" if was_dark else "light")
    QApplication.processEvents()


def _create_test_png(path: Path, width: int = 32, height: int = 24, color: QColor | None = None) -> None:
    """Write a valid PNG image to disk."""
    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(color or QColor(40, 120, 200, 255))
    assert img.save(str(path), "PNG")


# ---------------------------------------------------------------------------
# P1-35 / P1-36: AudioPlayerDialog theme tokens, i18n, lazy/async metadata
# ---------------------------------------------------------------------------


def test_audio_player_theme_tokens_and_reactivity(qtbot, tmp_path: Path, monkeypatch) -> None:
    """AudioPlayerDialog uses ThemeManager tokens instead of hardcoded #555/#2c2c2c and updates on theme switch."""
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)
    monkeypatch.setattr(
        "atbcmder.ui.audio_player_dialog.extract_audio_metadata",
        lambda p: (Path(p).stem, "Artist", "Album", None),
    )

    f1 = tmp_path / "song.mp3"
    f1.write_bytes(b"ID3dummy")

    tm = ThemeManager.instance()
    was_dark = tm.is_dark()
    try:
        tm.apply("light")
        QApplication.processEvents()

        dlg = AudioPlayerDialog([str(f1)], current_index=0)
        qtbot.addWidget(dlg)

        combined_light = dlg.cover_label.styleSheet() + dlg.playlist_widget.styleSheet() + dlg.styleSheet()
        assert "#555" not in combined_light.lower()
        assert "#2c2c2c" not in combined_light.lower()

        light_cover_ss = dlg.cover_label.styleSheet()
        tm.apply("dark")
        QApplication.processEvents()

        dark_cover_ss = dlg.cover_label.styleSheet()
        assert dark_cover_ss != light_cover_ss
        assert "#555" not in dark_cover_ss.lower()
        assert "#2c2c2c" not in dark_cover_ss.lower()
        dlg.close()
    finally:
        _restore_theme(was_dark)


def test_audio_player_lazy_async_metadata_cache_and_clean_stop(qtbot, tmp_path: Path, monkeypatch) -> None:
    """Playlist initializes with filenames without synchronous parsing, caches async results, and retires safely."""
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)

    calls: list[str] = []

    def fake_extract(filepath: str) -> tuple[str, str, str, bytes | None]:
        calls.append(filepath)
        return (f"Title-{Path(filepath).stem}", f"Artist-{Path(filepath).stem}", "Album-X", None)

    monkeypatch.setattr("atbcmder.ui.audio_player_dialog.extract_audio_metadata", fake_extract)
    monkeypatch.setattr(QThread, "terminate", lambda *a, **kw: pytest.fail("QThread.terminate() must not be called"))

    files = []
    for idx in range(3):
        p = tmp_path / f"track_{idx}.mp3"
        p.write_bytes(b"fake")
        files.append(str(p))

    dlg = AudioPlayerDialog(files, current_index=0)
    qtbot.addWidget(dlg)

    # All playlist items exist immediately without blocking constructor on every file synchronously.
    assert dlg.playlist_widget.count() == 3

    qtbot.waitUntil(lambda: len(dlg._metadata_cache) == 3, timeout=3000)
    assert dlg.playlist_widget.item(1).text() == "Title-track_1 - Artist-track_1"
    assert dlg.playlist_widget.item(2).text() == "Title-track_2 - Artist-track_2"

    calls_after_load = len(calls)
    dlg.play_track(1)
    QApplication.processEvents()
    # Playing an already-cached track must hit _metadata_cache rather than re-parsing.
    assert len(calls) == calls_after_load

    worker = dlg._metadata_worker
    dlg.close()
    QApplication.processEvents()
    assert dlg._metadata_worker is None
    if worker is not None and shiboken6.isValid(worker):
        assert not worker.isRunning()

    # Also verify closing while metadata extraction is in flight cancels/retires without terminate().
    gate = threading.Event()
    started = threading.Event()

    def slow_extract(filepath: str) -> tuple[str, str, str, bytes | None]:
        started.set()
        gate.wait(timeout=1.0)
        return (Path(filepath).stem, "SlowArtist", "SlowAlbum", None)

    monkeypatch.setattr("atbcmder.ui.audio_player_dialog.extract_audio_metadata", slow_extract)
    dlg2 = AudioPlayerDialog(files[:2], current_index=0)
    qtbot.addWidget(dlg2)
    assert started.wait(timeout=2.0)
    dlg2.close()
    gate.set()
    QApplication.processEvents()
    assert dlg2._metadata_worker is None


def test_audio_player_retranslate_updates_fallbacks_and_playlist(qtbot, tmp_path: Path, monkeypatch) -> None:
    """retranslate_ui updates track/artist fallback labels and playlist items dynamically."""
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)
    monkeypatch.setattr(
        "atbcmder.ui.audio_player_dialog.extract_audio_metadata",
        lambda p: (Path(p).stem, "Unknown Artist", "Unknown Album", None),
    )

    f1 = tmp_path / "demo.wav"
    f1.write_bytes(b"RIFF")

    prev_lang = current_language()
    try:
        change_language("en")
        dlg = AudioPlayerDialog([str(f1)], current_index=0)
        qtbot.addWidget(dlg)
        qtbot.waitUntil(lambda: str(f1) in dlg._metadata_cache, timeout=3000)

        en_artist_album = dlg.artist_album_label.text()
        assert "Unknown Artist" in en_artist_album
        assert "Unknown Album" in en_artist_album

        change_language("zh_CN")
        QApplication.processEvents()
        zh_artist_album = dlg.artist_album_label.text()
        assert zh_artist_album != en_artist_album
        assert "demo" in dlg.playlist_widget.item(0).text()

        dlg.close()
    finally:
        set_language(prev_lang)
        change_language(prev_lang)


# ---------------------------------------------------------------------------
# P1-44: DiffViewerDialog regular-file checks, explicit read errors, async offload
# ---------------------------------------------------------------------------


def test_diff_viewer_missing_file_reports_error_not_identical(qtbot, tmp_path: Path) -> None:
    """Missing file must show an explicit error instead of 'Files are identical'."""
    left = tmp_path / "exists.txt"
    left.write_text("hello\n", encoding="utf-8")
    missing = tmp_path / "does_not_exist.txt"

    dlg = DiffViewerDialog(str(left), str(missing))
    qtbot.addWidget(dlg)

    assert "identical" not in dlg._lbl_hunk.text().lower()
    assert not dlg._error_banner.isHidden()
    assert str(missing) in dlg._error_banner.text() or "does_not_exist.txt" in dlg._error_banner.text()
    assert dlg._right_unreadable is True
    assert dlg._editor_right.isReadOnly()
    assert not dlg._btn_save_right.isEnabled()
    dlg.close()


def test_diff_viewer_fifo_rejected_without_blocking(qtbot, tmp_path: Path) -> None:
    """FIFO special files are rejected via stat.S_ISREG without blocking or claiming identical."""
    left = tmp_path / "normal.txt"
    left.write_text("line1\n", encoding="utf-8")
    fifo = tmp_path / "pipe.fifo"
    os.mkfifo(fifo)

    dlg = DiffViewerDialog(str(left), str(fifo))
    qtbot.addWidget(dlg)

    assert dlg._right_unreadable is True
    assert not dlg._error_banner.isHidden()
    assert "identical" not in dlg._lbl_hunk.text().lower()
    assert "identical" not in dlg._status.currentMessage().lower()
    dlg.close()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores chmod 000 permissions")
def test_diff_viewer_unreadable_file_reports_permission_error(qtbot, tmp_path: Path) -> None:
    """Unreadable regular files (chmod 000) surface an error banner and lock editing."""
    left = tmp_path / "locked.txt"
    right = tmp_path / "other.txt"
    left.write_text("secret\n", encoding="utf-8")
    right.write_text("other\n", encoding="utf-8")
    os.chmod(left, 0o000)
    try:
        dlg = DiffViewerDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        assert dlg._left_unreadable is True
        assert not dlg._error_banner.isHidden()
        assert dlg._editor_left.isReadOnly()
        assert not dlg._btn_save_left.isEnabled()
        assert "identical" not in dlg._lbl_hunk.text().lower()
        dlg.close()
    finally:
        os.chmod(left, 0o644)


def test_diff_viewer_async_offload_when_above_threshold(qtbot, tmp_path: Path, monkeypatch) -> None:
    """Files exceeding _ASYNC_DIFF_THRESHOLD load asynchronously on _DiffLoadWorker and populate diff."""
    monkeypatch.setattr(diff_viewer_mod, "_ASYNC_DIFF_THRESHOLD", 8)

    left = tmp_path / "a.txt"
    right = tmp_path / "b.txt"
    left.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    right.write_text("alpha\nBETA\ngamma\n", encoding="utf-8")

    dlg = DiffViewerDialog(str(left), str(right))
    qtbot.addWidget(dlg)

    assert dlg._is_loading_async is True or dlg._result is not None
    qtbot.waitUntil(lambda: not dlg._is_loading_async and dlg._result is not None, timeout=3000)
    assert len(dlg._result.hunks) >= 1
    assert dlg._result.identical is False
    assert "BETA" in dlg._editor_right.toPlainText()
    assert dlg._error_banner.isHidden()
    dlg.close()


# ---------------------------------------------------------------------------
# P1-47 / P1-48 / P1-49 / P1-139: EditorWindow & CodeEditorWidget
# ---------------------------------------------------------------------------


def test_editor_tab_shortcut_does_not_hijack_replace_bar_focus(qtbot, tmp_path: Path, monkeypatch) -> None:
    """Tab/Backtab in ReplaceBar moves focus normally while mid-line Tab in code_editor inserts spaces."""
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Discard))

    f = tmp_path / "sample.py"
    f.write_text("hello world\nsecond line\n", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)

    try:
        # Tab is handled by CodeEditorWidget.keyPressEvent, never by a shortcut action.
        assert win._action_indent.shortcut().isEmpty()
        assert win._action_unindent.shortcut().isEmpty()

        win.show_replace()
        QApplication.processEvents()
        win.replace_bar.search_input.setFocus()
        QApplication.processEvents()
        assert win.replace_bar.search_input.hasFocus()

        QTest.keyClick(win.windowHandle(), Qt.Key.Key_Tab)
        QApplication.processEvents()
        focus_after_tab = QApplication.focusWidget()
        assert not win.replace_bar.search_input.hasFocus()
        assert focus_after_tab is not None and win.replace_bar.isAncestorOf(focus_after_tab)

        # Backtab moves focus backward inside ReplaceBar instead of hitting editor unindent.
        QTest.keyClick(win.windowHandle(), Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        QApplication.processEvents()
        assert win.replace_bar.search_input.hasFocus()

        # Focus back to code_editor at mid-line -> Tab inserts spaces without escaping to toolbar.
        win.code_editor.setFocus()
        cur = win.code_editor.textCursor()
        cur.setPosition(3)
        win.code_editor.setTextCursor(cur)
        QApplication.processEvents()

        before = win.code_editor.toPlainText()
        QTest.keyClick(win.windowHandle(), Qt.Key.Key_Tab)
        QApplication.processEvents()
        after = win.code_editor.toPlainText()
        assert len(after) > len(before)
        assert win.code_editor.hasFocus()
    finally:
        win._set_dirty(False)
        win.close()


def test_editor_load_file_rejects_fifo_and_broken_symlink(qtbot, tmp_path: Path, monkeypatch) -> None:
    """load_file rejects FIFOs and directories cleanly via os.stat before opening."""
    errors: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        staticmethod(lambda _p, _t, msg: errors.append(str(msg)) or QMessageBox.StandardButton.Ok),
    )

    fifo = tmp_path / "named_pipe"
    os.mkfifo(fifo)

    broken = tmp_path / "dangling_link.txt"
    broken.symlink_to(tmp_path / "missing_target.txt")

    win = EditorWindow("")
    qtbot.addWidget(win)
    try:
        assert win.load_file(str(fifo)) is False
        assert win.load_file(str(tmp_path)) is False
        assert win.load_file(str(broken)) is False
        assert len(errors) >= 2
    finally:
        win._set_dirty(False)
        win.close()


def test_editor_read_only_guards_replace_and_indent(qtbot, tmp_path: Path) -> None:
    """When CodeEditorWidget is read-only, replace/indent/newline mutations are blocked and actions disabled."""
    f = tmp_path / "ro.py"
    f.write_text("foo = 1\nfoo = 2\n", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    try:
        win.code_editor.setReadOnly(True)
        QApplication.processEvents()

        assert not win._action_replace.isEnabled()
        assert not win._action_indent.isEnabled()
        assert not win._action_unindent.isEnabled()
        assert not win._action_paste.isEnabled()
        assert not win._action_cut.isEnabled()

        # show_replace degrades to Find when read-only.
        win.show_replace()
        assert win.replace_bar.is_replace_visible is False

        win.replace_bar.search_input.setText("foo")
        win.replace_bar.replace_input.setText("bar")
        assert win.perform_replace() is False
        assert win.perform_replace_all() == 0

        win.code_editor.selectAll()
        win.indent_selection()
        win.unindent_selection()
        win.code_editor.insert_tab()
        win.code_editor.auto_indent_newline()

        assert win.code_editor.toPlainText() == "foo = 1\nfoo = 2\n"
    finally:
        win._set_dirty(False)
        win.close()


def test_editor_theme_init_reactivity_and_unsubscribe(qtbot, tmp_path: Path) -> None:
    """EditorWindow initializes CodeEditorWidget dark mode from ThemeManager, reacts live, and unsubscribes."""
    f = tmp_path / "theme.py"
    f.write_text("def hello():\n    return 42\n", encoding="utf-8")

    tm = ThemeManager.instance()
    was_dark = tm.is_dark()
    try:
        tm.apply("dark")
        QApplication.processEvents()

        win = EditorWindow(str(f))
        qtbot.addWidget(win)
        assert win.code_editor.highlighter.is_dark is True
        dark_sels = win.code_editor.extraSelections()
        dark_line_bg = dark_sels[0].format.background().color()
        assert dark_line_bg.lightness() < 128
        dark_formats = win.code_editor.document().firstBlock().layout().formats()
        assert dark_formats
        assert max(r.format.foreground().color().lightness() for r in dark_formats) > 140

        tm.apply("light")
        QApplication.processEvents()
        assert win.code_editor.highlighter.is_dark is False
        light_sels = win.code_editor.extraSelections()
        light_line_bg = light_sels[0].format.background().color()
        assert light_line_bg.lightness() > 200

        assert win._theme_connected is True
        win._set_dirty(False)
        win.close()
        QApplication.processEvents()
        assert win._theme_connected is False
        assert win._unsubscribe_i18n is None
    finally:
        _restore_theme(was_dark)


# ---------------------------------------------------------------------------
# P1-55 / P1-115: ImageEditor undo sync, crop cleanup, Save As, checkerboard
# ---------------------------------------------------------------------------


def test_image_editor_undo_restores_clean_state(qtbot, tmp_path: Path) -> None:
    """Adding an annotation and calling _undo() removes it and returns the document to its clean state."""
    img_path = tmp_path / "pic.png"
    _create_test_png(img_path, 40, 40)

    dlg = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()

    assert dlg._is_modified() is False

    # Simulate finishing a drawn rectangle annotation via canvas signal.
    rect_item = QGraphicsRectItem(4, 4, 16, 16)
    dlg.canvas.scene.addItem(rect_item)
    dlg.canvas.annotation_added.emit(rect_item, "Rect", "Rectangle")
    QApplication.processEvents()

    assert dlg._is_modified() is True
    assert len(dlg._annotations) == 1
    assert dlg._undo_stack.index() == 1  # one chronological step: the annotation
    assert dlg._anno_list.count() == 1

    dlg._undo()
    QApplication.processEvents()

    assert len(dlg._annotations) == 0
    assert dlg._undo_stack.index() == 0
    assert dlg._anno_list.count() == 0
    assert dlg._is_modified() is False
    dlg.close()


def test_image_editor_clears_crop_overlay_and_updates_save_as_title(qtbot, tmp_path: Path, monkeypatch) -> None:
    """Switching away from Crop or saving clears transient crop item; Save As updates filepath and filename."""
    img_path = tmp_path / "orig.png"
    saved_path = tmp_path / "renamed.png"
    _create_test_png(img_path, 60, 40)

    dlg = ImageEditorDialog(str(img_path))
    qtbot.addWidget(dlg)
    QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()

    # Create transient crop rectangle by simulating press + move while Crop tool is active.
    dlg.canvas.set_tool(ToolType.CROP)
    dlg.canvas.start_pos = QPointF(5, 5)
    from PySide6.QtWidgets import QGraphicsRectItem

    crop_box = QGraphicsRectItem(5, 5, 20, 20)
    dlg.canvas.scene.addItem(crop_box)
    dlg.canvas.current_item = crop_box
    dlg._btn_start_crop.setChecked(True)

    # Switching tool via tools_stack clears orphaned crop item and unchecks Start Crop button.
    dlg.tools_stack.setCurrentIndex(1)
    QApplication.processEvents()
    assert dlg.canvas.current_item is None
    assert dlg._btn_start_crop.isChecked() is False

    # Re-create transient crop overlay and trigger Save As -> must clear crop box and update filename/title.
    dlg.canvas.set_tool(ToolType.CROP)
    crop_box2 = QGraphicsRectItem(2, 2, 18, 18)
    dlg.canvas.scene.addItem(crop_box2)
    dlg.canvas.current_item = crop_box2

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **kw: (str(saved_path), "PNG (*.png)")),
    )
    assert dlg._save_as() is True
    assert dlg.canvas.current_item is None
    assert dlg.filepath == str(saved_path)
    assert dlg.filename == "renamed.png"
    assert "renamed.png" in dlg.windowTitle()

    # Verify retranslation keeps the new filename rather than reverting to orig.png.
    dlg.retranslate_ui()
    assert "renamed.png" in dlg.windowTitle()
    dlg.close()


def test_image_editor_checkerboard_respects_theme_polarity(qtbot, tmp_path: Path) -> None:
    """CheckerboardScene matches Light vs Dark ThemeManager polarity and updates on theme change."""
    img_path = tmp_path / "board.png"
    _create_test_png(img_path, 24, 24)

    tm = ThemeManager.instance()
    was_dark = tm.is_dark()
    try:
        tm.apply("light")
        QApplication.processEvents()
        scene = CheckerboardScene()
        assert scene.color1.lightness() > 200
        assert scene.color2.lightness() > 150

        dlg = ImageEditorDialog(str(img_path))
        qtbot.addWidget(dlg)
        QThreadPool.globalInstance().waitForDone(3000)
        assert dlg.canvas.scene.color1.lightness() > 200

        tm.apply("dark")
        QApplication.processEvents()
        assert dlg.canvas.scene.color1.lightness() < 100
        assert dlg.canvas.scene.color2.lightness() < 100

        assert dlg._theme_connected is True
        dlg.close()
        QApplication.processEvents()
        assert dlg._theme_connected is False
    finally:
        _restore_theme(was_dark)


# ---------------------------------------------------------------------------
# P1-56: ImageViewerDialog error label clearing, index clamping, i18n
# ---------------------------------------------------------------------------


def test_image_viewer_error_preserves_text_clamps_index_and_unsubscribes(qtbot, tmp_path: Path) -> None:
    """Error after scaled QMovie preserves text, out-of-range index clamps cleanly, and close unsubscribes."""
    # 1x1 valid animated-like or regular PNG first, then corrupt file.
    good = tmp_path / "good.png"
    bad = tmp_path / "broken.png"
    _create_test_png(good, 32, 32)
    bad.write_bytes(b"not-a-valid-image")

    prev_lang = current_language()
    try:
        change_language("en")
        # Pass out-of-range index -> must clamp instead of crashing or showing wrong index.
        dlg = ImageViewerDialog(str(bad), file_list=[str(good), str(bad)], current_index=999)
        qtbot.addWidget(dlg)

        assert dlg._current_idx == 1
        assert dlg._load_error is True
        assert "broken.png" in dlg.image_label.text()
        assert "Cannot load image" in dlg.image_label.text()
        assert dlg.image_label.pixmap() is None or dlg.image_label.pixmap().isNull()
        assert dlg.image_label.hasScaledContents() is False

        # Live language change retranslates the active error text.
        en_err = dlg.image_label.text()
        change_language("zh_CN")
        QApplication.processEvents()
        assert dlg.image_label.text() != en_err
        assert "broken.png" in dlg.image_label.text()

        # Navigating backward loads good image and clears error state.
        dlg._prev_image()
        assert dlg._current_idx == 0
        assert dlg._load_error is False
        assert dlg.image_label.pixmap() is not None
        assert not dlg.image_label.pixmap().isNull()

        # Simulate animated GIF sizing constraints prior to navigating to corrupt image.
        dlg.image_label.setScaledContents(True)
        dlg.image_label.setFixedSize(120, 120)

        # Navigating forward again cleanly resets sizing constraints and re-shows error.
        dlg._next_image()
        assert dlg._load_error is True
        assert dlg.image_label.hasScaledContents() is False
        assert dlg.image_label.minimumWidth() < 120
        assert "broken.png" in dlg.image_label.text()

        assert dlg._unsubscribe_i18n is not None
        dlg.close()
        QApplication.processEvents()
        assert dlg._unsubscribe_i18n is None
    finally:
        set_language(prev_lang)
        change_language(prev_lang)


# ---------------------------------------------------------------------------
# P1-102: QuickViewPropertiesWidget i18n persistence across reloads & cleanup
# ---------------------------------------------------------------------------


def test_quick_view_properties_i18n_survives_reloads_and_unsubscribes_on_cleanup(qtbot, tmp_path: Path) -> None:
    """Switching files does not leak or drop QuickView i18n subscription; cleanup() unsubscribes idempotently."""
    f0 = tmp_path / "note.txt"
    f1 = tmp_path / "one.bin"
    f2 = tmp_path / "two.bin"
    f0.write_text("preview text", encoding="utf-8")
    f1.write_bytes(b"\x00\x01first binary")
    f2.write_bytes(b"\x00\x02second binary")

    prev_lang = current_language()
    try:
        change_language("en")
        container = QuickViewContainer()
        qtbot.addWidget(container)
        props: QuickViewPropertiesWidget = container.properties_widget

        container.load_file(str(f0))
        container.load_file(str(f1))
        container.load_file(str(f2))
        QApplication.processEvents()

        assert props._unsubscribe_i18n is not None
        assert "two.bin" in props.lbl_full_path_val.text()

        # Language switch after load_file still updates live QuickViewPropertiesWidget labels.
        en_meta_title = props.meta_group.title()
        change_language("zh_CN")
        QApplication.processEvents()
        assert props.meta_group.title() != en_meta_title

        # cleanup() must clear the i18n unsubscriber idempotently without raising on repeated calls.
        container.cleanup()
        assert props._unsubscribe_i18n is None
        props.cleanup()
        assert props._unsubscribe_i18n is None
    finally:
        set_language(prev_lang)
        change_language(prev_lang)
