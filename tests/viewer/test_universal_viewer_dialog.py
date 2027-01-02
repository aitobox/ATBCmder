"""Unit and integration tests for UniversalViewerDialog, toolbar, shortcuts, and navigation."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any
import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QKeyEvent, QKeySequence, QImage
from PySide6.QtWidgets import QLineEdit, QDialog

from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.text_panel import TextPanel
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel


def test_universal_viewer_dialog_init_and_navigation(tmp_path, qtbot):
    f1 = tmp_path / "file1.txt"
    f2 = tmp_path / "file2.txt"
    f3 = tmp_path / "file3.txt"
    f1.write_text("Hello file 1")
    f2.write_text("Hello file 2")
    f3.write_text("Hello file 3")

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2), str(f3)])
    qtbot.addWidget(dlg)
    dlg.show()

    # Title check (should include filename and position)
    assert "file1.txt" in dlg.windowTitle()
    assert "(1/3)" in dlg.windowTitle()
    assert not dlg._action_prev.isEnabled()
    assert dlg._action_next.isEnabled()

    # Navigate next
    dlg.navigate_next_file()
    assert "file2.txt" in dlg.windowTitle()
    assert "(2/3)" in dlg.windowTitle()
    assert dlg._action_prev.isEnabled()
    assert dlg._action_next.isEnabled()

    # Navigate next to end
    dlg.navigate_next_file()
    assert "file3.txt" in dlg.windowTitle()
    assert "(3/3)" in dlg.windowTitle()
    assert dlg._action_prev.isEnabled()
    assert not dlg._action_next.isEnabled()

    # Navigate prev
    dlg.navigate_prev_file()
    assert "file2.txt" in dlg.windowTitle()
    assert "(2/3)" in dlg.windowTitle()

    dlg.navigate_prev_file()
    assert "file1.txt" in dlg.windowTitle()
    assert "(1/3)" in dlg.windowTitle()


def test_universal_viewer_dialog_single_file_title(tmp_path, qtbot):
    f1 = tmp_path / "single.txt"
    f1.write_text("Single file content")

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1)])
    qtbot.addWidget(dlg)
    dlg.show()

    assert "single.txt" in dlg.windowTitle()
    assert "(" not in dlg.windowTitle()  # No (1/1) suffix for single file


def test_universal_viewer_dialog_shortcuts(tmp_path, qtbot, monkeypatch):
    f1 = tmp_path / "file1.txt"
    f2 = tmp_path / "file2.txt"
    f1.write_text("Line 1\nLine 2\nLine 3")
    f2.write_text("Second file content")

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2)])
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, TextPanel)

    # 1. Test 'N' shortcut to go next
    event_n = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_N, Qt.KeyboardModifier.NoModifier, "N")
    dlg.keyPressEvent(event_n)
    assert "file2.txt" in dlg.windowTitle()

    # 2. Test 'P' shortcut to go prev
    event_p = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_P, Qt.KeyboardModifier.NoModifier, "P")
    dlg.keyPressEvent(event_p)
    assert "file1.txt" in dlg.windowTitle()

    # 3. Test Alt+W (toggle wrap)
    init_wrap = panel.code_viewer.is_word_wrap_enabled
    event_wrap = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_W, Qt.KeyboardModifier.AltModifier)
    dlg.keyPressEvent(event_wrap)
    assert panel.code_viewer.is_word_wrap_enabled != init_wrap

    # 4. Test Alt+L (toggle line numbers)
    init_lines = panel.code_viewer.line_numbers_visible
    event_lines = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_L, Qt.KeyboardModifier.AltModifier)
    dlg.keyPressEvent(event_lines)
    assert panel.code_viewer.line_numbers_visible != init_lines

    # 5. Test 2 and 1 (Hex / Text mode)
    event_hex = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_2, Qt.KeyboardModifier.NoModifier, "2")
    dlg.keyPressEvent(event_hex)
    assert panel._hex_mode is True

    event_text = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_1, Qt.KeyboardModifier.NoModifier, "1")
    dlg.keyPressEvent(event_text)
    assert panel._hex_mode is False

    # 6. Test Ctrl+F (show search bar)
    assert not panel.search_bar.isVisible()
    event_search = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    dlg.keyPressEvent(event_search)
    assert panel.search_bar.isVisible()

    # 7. Test Esc to hide search bar first
    event_esc = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(event_esc)
    assert not panel.search_bar.isVisible()
    assert dlg.isVisible()

    # 8. Test F3 and Shift+F3 (Find next / prev)
    find_next_called = []
    find_prev_called = []
    monkeypatch.setattr(panel, "find_next", lambda: find_next_called.append(True))
    monkeypatch.setattr(panel, "find_prev", lambda: find_prev_called.append(True))

    event_f3 = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F3, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(event_f3)
    assert len(find_next_called) == 1

    event_shift_f3 = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F3, Qt.KeyboardModifier.ShiftModifier)
    dlg.keyPressEvent(event_shift_f3)
    assert len(find_prev_called) == 1

    # 9. Test F5 (toggle tail)
    tail_called = []
    monkeypatch.setattr(panel, "toggle_tail_mode", lambda: tail_called.append(True))
    event_f5 = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F5, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(event_f5)
    assert len(tail_called) == 1

    # 10. Test Zoom shortcuts (Ctrl++, Ctrl+-, Ctrl+0)
    zoom_in_called = []
    zoom_out_called = []
    zoom_reset_called = []
    monkeypatch.setattr(panel, "zoom_in", lambda: zoom_in_called.append(True))
    monkeypatch.setattr(panel, "zoom_out", lambda: zoom_out_called.append(True))
    monkeypatch.setattr(panel, "zoom_reset", lambda: zoom_reset_called.append(True))

    event_zin = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Plus, Qt.KeyboardModifier.ControlModifier)
    dlg.keyPressEvent(event_zin)
    assert len(zoom_in_called) == 1

    event_zout = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Minus, Qt.KeyboardModifier.ControlModifier)
    dlg.keyPressEvent(event_zout)
    assert len(zoom_out_called) == 1

    event_zreset = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    dlg.keyPressEvent(event_zreset)
    assert len(zoom_reset_called) == 1

    # 11. Test Ctrl+G (Goto line dialog)
    goto_called = []
    monkeypatch.setattr(panel, "goto_line_dialog", lambda: goto_called.append(True))
    event_goto = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_G, Qt.KeyboardModifier.ControlModifier)
    dlg.keyPressEvent(event_goto)
    assert len(goto_called) == 1


def test_universal_viewer_dialog_search_input_focus_guard(tmp_path, qtbot):
    """Ensure typing letters like 'n', 'p', '1', '2' in search bar does not trigger navigation."""
    f1 = tmp_path / "file1.txt"
    f2 = tmp_path / "file2.txt"
    f1.write_text("Hello file 1")
    f2.write_text("Hello file 2")

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2)])
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    panel.show_search_bar()
    panel.search_bar.search_input.setFocus()
    assert dlg.focusWidget() == panel.search_bar.search_input

    # Type 'n' while search input is focused
    event_n = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_N, Qt.KeyboardModifier.NoModifier, "n")
    dlg.keyPressEvent(event_n)
    # File should still be file1.txt (did NOT navigate)
    assert "file1.txt" in dlg.windowTitle()


def test_universal_viewer_dialog_fullscreen_and_close(tmp_path, qtbot):
    f1 = tmp_path / "test.txt"
    f1.write_text("Hello fullscreen")

    dlg = UniversalViewerDialog(str(f1))
    qtbot.addWidget(dlg)
    dlg.show()

    # F11 toggles fullscreen
    event_f11 = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F11, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(event_f11)
    assert dlg.isFullScreen()

    # Esc while fullscreen exits fullscreen without closing dialog
    event_esc = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(event_esc)
    assert not dlg.isFullScreen()
    assert dlg.isVisible()

    # Esc while normal closes dialog
    dlg.keyPressEvent(event_esc)
    assert not dlg.isVisible()


def test_universal_viewer_dialog_toolbar_actions(tmp_path, qtbot, monkeypatch):
    f1 = tmp_path / "file1.txt"
    f2 = tmp_path / "file2.txt"
    f1.write_text("Sample file 1")
    f2.write_text("Sample file 2")

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2)])
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, TextPanel)

    # Test Hex action
    dlg._action_hex_mode.trigger()
    assert panel._hex_mode is True

    # Test Text action
    dlg._action_text_mode.trigger()
    assert panel._hex_mode is False

    # Test Wrap action
    wrap_before = panel.code_viewer.is_word_wrap_enabled
    dlg._action_wrap.trigger()
    assert panel.code_viewer.is_word_wrap_enabled != wrap_before

    # Test Line Numbers action
    lines_before = panel.code_viewer.line_numbers_visible
    dlg._action_line_nums.trigger()
    assert panel.code_viewer.line_numbers_visible != lines_before

    # Test Next / Prev actions
    dlg._action_next.trigger()
    assert "file2.txt" in dlg.windowTitle()

    dlg._action_prev.trigger()
    assert "file1.txt" in dlg.windowTitle()

    # Test Tail action
    tail_called = []
    monkeypatch.setattr(panel, "toggle_tail_mode", lambda: tail_called.append(True))
    dlg._action_tail.trigger()
    assert len(tail_called) == 1

    # Test Search action
    dlg._action_search.trigger()
    assert panel.search_bar.isVisible()

    # Test Goto Line action
    goto_called = []
    monkeypatch.setattr(panel, "goto_line_dialog", lambda: goto_called.append(True))
    dlg._action_goto_line.trigger()
    assert len(goto_called) == 1

    # Test Fullscreen action
    dlg._action_fullscreen.trigger()
    assert dlg.isFullScreen()
    dlg._action_fullscreen.trigger()
    assert not dlg.isFullScreen()

    # Test Retranslate UI
    dlg.retranslate_ui()
    assert "file1.txt" in dlg.windowTitle()


def test_universal_viewer_dialog_panel_switch_on_navigation(tmp_path, qtbot):
    """Test switching between different file types switches stacked panel."""
    txt_file = tmp_path / "doc.txt"
    txt_file.write_text("Hello Text")

    img_file = tmp_path / "image.png"
    img = QImage(10, 10, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.red)
    img.save(str(img_file))

    dlg = UniversalViewerDialog(str(txt_file), file_list=[str(txt_file), str(img_file)])
    qtbot.addWidget(dlg)
    dlg.show()

    assert isinstance(dlg.stack.currentWidget(), TextPanel)

    # Navigate to image
    dlg.navigate_next_file()
    assert isinstance(dlg.stack.currentWidget(), ImagePanel)
    assert "image.png" in dlg.windowTitle()

    # Navigate back to text
    dlg.navigate_prev_file()
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    assert "doc.txt" in dlg.windowTitle()


def test_universal_viewer_dialog_fallback_on_load_error(tmp_path, qtbot, monkeypatch):
    """Test falling back to TextPanel when a specialized panel fails to load."""
    img_file = tmp_path / "broken.png"
    img_file.write_text("not an image")

    class FailingPanel(BaseViewerPanel):
        SUPPORTED_EXTENSIONS = frozenset({".png"})

        def load(self, filepath: str) -> None:
            raise RuntimeError("Corrupt image data")

    monkeypatch.setattr(
        UniversalViewerDialog,
        "_panel_class_for_file",
        lambda self, fp: FailingPanel if fp.endswith(".png") else TextPanel,
    )

    dlg = UniversalViewerDialog(str(img_file))
    qtbot.addWidget(dlg)
    dlg.show()

    # Should fall back to TextPanel without crashing
    assert isinstance(dlg.stack.currentWidget(), TextPanel)


def test_universal_viewer_dialog_media_toolbar_stays_visible(tmp_path, qtbot):
    """The compact top bar stays up for media and adapts when switching to text."""
    from atbcmder.ui.universal_viewer.media_panel import MediaPanel
    vid_file = tmp_path / "movie.mp4"
    txt_file = tmp_path / "readme.txt"
    vid_file.write_text("dummy video")
    txt_file.write_text("dummy text")

    dlg = UniversalViewerDialog(str(vid_file), file_list=[str(vid_file), str(txt_file)])
    qtbot.addWidget(dlg)
    dlg.show()

    assert isinstance(dlg.stack.currentWidget(), MediaPanel)
    assert not dlg.toolbar.isHidden()
    assert not dlg._action_wrap.isVisible()
    assert dlg._action_preview_mode.isChecked()

    dlg.navigate_next_file()
    assert isinstance(dlg.stack.currentWidget(), TextPanel)
    assert not dlg.toolbar.isHidden()
    assert dlg._action_text_mode.isVisible()
    assert dlg._action_wrap.isVisible()
    assert not dlg._action_preview_mode.isVisible()

    dlg.navigate_prev_file()
    assert isinstance(dlg.stack.currentWidget(), MediaPanel)
    assert not dlg.toolbar.isHidden()

    dlg.close()


def test_universal_viewer_dialog_pdf_toolbar_visible(tmp_path, qtbot):
    """PDF keeps the shared top bar (navigation, mode selector, file actions)."""
    from atbcmder.ui.universal_viewer.pdf_panel import QTPDF_AVAILABLE, PdfPanel
    if not QTPDF_AVAILABLE:
        return

    pdf_file = tmp_path / "sample.pdf"
    pdf_file.write_text("dummy pdf")

    dlg = UniversalViewerDialog(str(pdf_file))
    qtbot.addWidget(dlg)
    dlg.show()

    assert isinstance(dlg.stack.currentWidget(), PdfPanel)
    assert not dlg.toolbar.isHidden()
    assert dlg._action_search.isVisible()
    dlg.close()


def test_universal_viewer_escape_markdown_panel(tmp_path, qtbot, monkeypatch):
    """Test that pressing ESC in Markdown viewer closes the dialog (or hides search bar first)."""
    from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
    md_file = tmp_path / "test.md"
    md_file.write_text("# Hello Markdown\n\nThis is a test.")

    dlg = UniversalViewerDialog(str(md_file))
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, MarkdownPanel)

    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))

    # 1. Normal state: ESC must close the dialog
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1

    # 2. Search bar open: first ESC hides search bar, second ESC closes dialog
    closed.clear()
    panel.show_search_bar()
    assert panel.search_bar.isVisible()

    dlg._esc_shortcut.activated.emit()
    assert not panel.search_bar.isVisible()
    assert len(closed) == 0

    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_escape_sqlite_panel(tmp_path, qtbot, monkeypatch):
    """Test that pressing ESC in SQLite viewer closes the dialog (or hides search bar first)."""
    import sqlite3
    from atbcmder.ui.universal_viewer.sqlite_panel import SqlitePanel
    db_file = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE t (id INT, val TEXT)")
    conn.execute("INSERT INTO t VALUES (1, 'demo')")
    conn.commit()
    conn.close()

    dlg = UniversalViewerDialog(str(db_file))
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, SqlitePanel)

    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))

    # Normal state: ESC closes dialog
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1

    # Search open: first ESC hides search, second closes dialog
    closed.clear()
    panel.show_search_bar()
    assert panel.search_bar.isVisible()

    dlg._esc_shortcut.activated.emit()
    assert not panel.search_bar.isVisible()
    assert len(closed) == 0

    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_escape_data_panel(tmp_path, qtbot, monkeypatch):
    """Test that pressing ESC in Data viewer closes dialog (or clears filter if focused and has text)."""
    from atbcmder.ui.universal_viewer.data_panel import DataPanel
    json_file = tmp_path / "data.json"
    json_file.write_text('{"name": "test", "items": [1, 2, 3]}')

    dlg = UniversalViewerDialog(str(json_file))
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, DataPanel)

    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))

    # 1. Normal state: ESC closes dialog
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1

    # 2. Filter edit with text: first ESC clears text, second ESC closes dialog
    closed.clear()
    panel.filter_edit.setText("test filter")
    assert panel.filter_edit.text() == "test filter"

    dlg._esc_shortcut.activated.emit()
    assert panel.filter_edit.text() == ""
    assert len(closed) == 0

    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_escape_pdf_panel(tmp_path, qtbot, monkeypatch):
    """Test that pressing ESC in PDF viewer hides search_bar_widget first, then closes dialog."""
    from atbcmder.ui.universal_viewer.pdf_panel import QTPDF_AVAILABLE, PdfPanel
    if not QTPDF_AVAILABLE:
        return

    pdf_file = tmp_path / "sample.pdf"
    pdf_file.write_text("dummy pdf")

    dlg = UniversalViewerDialog(str(pdf_file))
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, PdfPanel)

    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))

    # Normal state: ESC closes dialog
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1

    # Search open: first ESC hides search, second closes dialog
    closed.clear()
    panel.show_search_bar()
    assert panel.search_bar_widget.isVisible()

    dlg._esc_shortcut.activated.emit()
    assert not panel.search_bar_widget.isVisible()
    assert len(closed) == 0

    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_escape_fullscreen(tmp_path, qtbot, monkeypatch):
    """Test that ESC exits fullscreen first, then closes dialog on second press."""
    txt_file = tmp_path / "hello.txt"
    txt_file.write_text("hello")

    dlg = UniversalViewerDialog(str(txt_file))
    qtbot.addWidget(dlg)
    dlg.show()

    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))
    monkeypatch.setattr(dlg, "isFullScreen", lambda: True)

    normal_called = []
    monkeypatch.setattr(dlg, "showNormal", lambda: normal_called.append(True))

    # In fullscreen: first ESC calls showNormal
    dlg._esc_shortcut.activated.emit()
    assert len(normal_called) == 1
    assert len(closed) == 0

    # Next press when not fullscreen: closes dialog
    monkeypatch.setattr(dlg, "isFullScreen", lambda: False)
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_switch_file_resets_search_bar(tmp_path, qtbot, monkeypatch):
    """Test that navigating next file resets search bar, allowing ESC to close dialog immediately."""
    from atbcmder.ui.universal_viewer.markdown_panel import MarkdownPanel
    f1 = tmp_path / "doc1.md"
    f2 = tmp_path / "doc2.md"
    f1.write_text("# Doc 1")
    f2.write_text("# Doc 2")

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2)])
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, MarkdownPanel)

    # Open search bar in doc1
    panel.show_search_bar()
    panel.search_bar.search_input.setText("keyword")
    assert panel.search_bar.isVisible()
    assert panel.search_bar.search_input.text() == "keyword"

    # Navigate next file
    dlg.navigate_next_file()
    assert "doc2.md" in dlg.windowTitle()

    # Search bar should be closed and reset for doc2
    assert not panel.search_bar.isVisible()
    assert panel.search_bar.search_input.text() == ""

    # ESC should immediately close the dialog on doc2
    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_switch_file_resets_data_filter(tmp_path, qtbot, monkeypatch):
    """Test that navigating between data files resets the filter text."""
    from atbcmder.ui.universal_viewer.data_panel import DataPanel
    f1 = tmp_path / "d1.json"
    f2 = tmp_path / "d2.json"
    f1.write_text('{"a": 1}')
    f2.write_text('{"b": 2}')

    dlg = UniversalViewerDialog(str(f1), file_list=[str(f1), str(f2)])
    qtbot.addWidget(dlg)
    dlg.show()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, DataPanel)

    # Type filter in d1
    panel.filter_edit.setText("test_filter")
    assert panel.filter_edit.text() == "test_filter"

    # Navigate next
    dlg.navigate_next_file()
    assert "d2.json" in dlg.windowTitle()

    # Filter should be cleared
    assert panel.filter_edit.text() == ""

    # ESC closes dialog
    closed = []
    monkeypatch.setattr(dlg, "close", lambda: closed.append(True))
    dlg._esc_shortcut.activated.emit()
    assert len(closed) == 1


def test_universal_viewer_dialog_focuses_code_viewer_with_caret(tmp_path, qtbot):
    """Test that UniversalViewerDialog gives focus to code_viewer with visible 1px caret."""
    txt_file = tmp_path / "hello.txt"
    txt_file.write_text("Hello World Content\nSecond line")

    dlg = UniversalViewerDialog(str(txt_file))
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.activateWindow()

    panel = dlg.stack.currentWidget()
    assert hasattr(panel, "code_viewer")
    qtbot.waitUntil(lambda: panel.code_viewer.hasFocus(), timeout=5000)
    assert panel.code_viewer.hasFocus() is True
    assert panel.code_viewer.cursorWidth() == 1


def test_universal_viewer_dialog_f6_toggles_caret(tmp_path, qtbot):
    """Test that pressing F6 in UniversalViewerDialog toggles caret between 1px and 0px."""
    from PySide6.QtGui import QKeyEvent

    txt_file = tmp_path / "caret_f6.txt"
    txt_file.write_text("Line 1\nLine 2")

    dlg = UniversalViewerDialog(str(txt_file))
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.activateWindow()

    panel = dlg.stack.currentWidget()
    assert hasattr(panel, "code_viewer")
    assert panel.code_viewer.cursorWidth() == 1

    # Press F6 -> toggles caret off
    f6_event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F6, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(f6_event)
    assert panel.code_viewer.cursorWidth() == 0

    # Press F6 again -> toggles caret on
    dlg.keyPressEvent(f6_event)
    assert panel.code_viewer.cursorWidth() == 1








def test_viewer_edit_action_hands_image_to_owner_editor(tmp_path, qtbot):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QMainWindow

    img_path = tmp_path / "photo.png"
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(img_path))

    class _Owner(QMainWindow):
        def __init__(self):
            super().__init__()
            self.opened: list[str] = []

        def _open_editor(self, path):
            self.opened.append(path)

    owner = _Owner()
    qtbot.addWidget(owner)
    dlg = UniversalViewerDialog(str(img_path), owner)
    qtbot.addWidget(dlg)
    assert dlg._action_edit.isVisible()
    dlg._action_edit.trigger()
    assert owner.opened == [str(img_path)]
    dlg.close()


def test_viewer_edit_action_hidden_for_non_editable_files(tmp_path, qtbot):
    f = tmp_path / "old.doc"  # a binary document no built-in editor opens
    f.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600))
    dlg = UniversalViewerDialog(str(f))
    qtbot.addWidget(dlg)
    assert not dlg._action_edit.isEnabled()
    dlg.close()


def _save_solid_png(path: Path, color: Qt.GlobalColor, size: tuple[int, int] = (40, 30)) -> str:
    img = QImage(size[0], size[1], QImage.Format.Format_RGB32)
    img.fill(color)
    assert img.save(str(path))
    return str(path)


def test_image_viewer_left_right_arrow_navigation(tmp_path, qtbot):
    """Left/Right arrows navigate images even when InteractiveImageView holds focus."""
    from PySide6.QtWidgets import QApplication

    p1 = _save_solid_png(tmp_path / "img1.png", Qt.GlobalColor.red)
    p2 = _save_solid_png(tmp_path / "img2.png", Qt.GlobalColor.green)
    p3 = _save_solid_png(tmp_path / "img3.png", Qt.GlobalColor.blue)

    dlg = UniversalViewerDialog(p1, file_list=[p1, p2, p3])
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.activateWindow()
    QApplication.processEvents()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, ImagePanel)
    panel.view.setFocus()
    QApplication.processEvents()
    assert dlg.focusWidget() is panel.view

    # Right arrow (including macOS KeypadModifier) moves to img2 and keeps focus usable.
    qtbot.keyClick(panel.view, Qt.Key.Key_Right, Qt.KeyboardModifier.KeypadModifier)
    assert dlg.filepath == p2
    assert "img2.png" in dlg.windowTitle()
    assert dlg.focusWidget() is panel.view

    # Second Right arrow advances to img3; a third stays at boundary (wrap=False).
    qtbot.keyClick(panel.view, Qt.Key.Key_Right)
    assert dlg.filepath == p3
    qtbot.keyClick(panel.view, Qt.Key.Key_Right)
    assert dlg.filepath == p3

    # Left arrow steps back through img2 -> img1 and stops at boundary.
    qtbot.keyClick(panel.view, Qt.Key.Key_Left, Qt.KeyboardModifier.KeypadModifier)
    assert dlg.filepath == p2
    qtbot.keyClick(panel.view, Qt.Key.Key_Left)
    assert dlg.filepath == p1
    qtbot.keyClick(panel.view, Qt.Key.Key_Left)
    assert dlg.filepath == p1

    # Modified arrows must not hijack navigation.
    qtbot.keyClick(panel.view, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert dlg.filepath == p1

    # Text entry focus guard: Left/Right must yield when a QLineEdit has focus.
    edit = QLineEdit(panel)
    edit.show()
    edit.setFocus()
    QApplication.processEvents()
    assert dlg.focusWidget() is edit
    dlg.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
    assert dlg.filepath == p1
    edit.hide()

    # Wrap behavior matches P / N when navigator wrap is enabled.
    dlg.navigator.wrap = True
    panel.view.setFocus()
    qtbot.keyClick(panel.view, Qt.Key.Key_Left)
    assert dlg.filepath == p3
    qtbot.keyClick(panel.view, Qt.Key.Key_Right)
    assert dlg.filepath == p1
    dlg.close()


def test_image_viewer_fullscreen_hides_and_restores_chrome(tmp_path, qtbot):
    """ImagePanel enters clean fullscreen, hides/reveals chrome, refits, and restores cleanly."""
    from PySide6.QtWidgets import QApplication, QMainWindow
    from atbcmder.ui.universal_viewer.base_panel import ViewerCapabilities

    img_path = _save_solid_png(tmp_path / "photo.png", Qt.GlobalColor.darkCyan, size=(1600, 1000))
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner.show()

    dlg = UniversalViewerDialog(img_path, parent=owner, file_list=[img_path])
    qtbot.addWidget(dlg)
    dlg.resize(600, 400)
    dlg.show()
    QApplication.processEvents()

    panel = dlg.stack.currentWidget()
    assert isinstance(panel, ImagePanel)
    assert panel.supports(ViewerCapabilities.FULLSCREEN_AUTO_HIDE)
    # Ownership stays on owner while QWindow transientParent is detached for macOS fullscreen.
    assert dlg.parent() is owner
    if dlg.windowHandle() is not None:
        assert dlg.windowHandle().transientParent() is None

    assert not dlg.toolbar.isHidden()
    assert not panel.info_lbl.isHidden()

    # Enter fullscreen via F11 -> top toolbar, info bar, and floating overlay hide.
    dlg.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F11, Qt.KeyboardModifier.NoModifier))
    qtbot.waitUntil(dlg.isFullScreen, timeout=2000)
    QApplication.processEvents()

    assert dlg.toolbar.isHidden()
    assert panel.info_lbl.isHidden()
    assert panel.toolbar.isHidden()
    assert panel.view.is_fit_mode()

    # Pointer movement reveals overlay chrome; idle timeout hides it again.
    panel.on_user_active()
    assert not panel.toolbar.isHidden()
    assert not dlg.toolbar.isHidden()
    panel._on_fullscreen_idle()
    assert panel.toolbar.isHidden()
    assert dlg.toolbar.isHidden()

    # Exit fullscreen via Esc -> restores toolbar, info_lbl, and stays visible.
    dlg._handle_escape()
    qtbot.waitUntil(lambda: not dlg.isFullScreen(), timeout=2000)
    QApplication.processEvents()

    assert dlg.isVisible()
    assert not dlg.toolbar.isHidden()
    assert not panel.info_lbl.isHidden()

    # Alt+Enter also toggles fullscreen on and back off cleanly.
    alt_enter = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.AltModifier)
    dlg.keyPressEvent(alt_enter)
    qtbot.waitUntil(dlg.isFullScreen, timeout=2000)
    QApplication.processEvents()
    assert dlg.toolbar.isHidden()
    assert panel.info_lbl.isHidden()

    dlg.keyPressEvent(alt_enter)
    qtbot.waitUntil(lambda: not dlg.isFullScreen(), timeout=2000)
    QApplication.processEvents()
    assert not dlg.toolbar.isHidden()
    assert not panel.info_lbl.isHidden()
    dlg.close()
