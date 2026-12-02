"""
Tests for integrated TextPanel in Universal Viewer.
"""
from __future__ import annotations

import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QInputDialog

from atbcmder.ui.universal_viewer.text_panel import (
    MAX_TEXT_SIZE,
    TextPanel,
)
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.search_bar import ViewerSearchBar
from atbcmder.ui.universal_viewer.status_bar import ViewerStatusBar
from atbcmder.ui.universal_viewer.highlighter_pygments import PygmentsHighlighter
from atbcmder.ui.universal_viewer.tail_watcher import FileTailWatcher


DEFAULT_VIEWER_TIMEOUT: int = 15000


def test_text_panel_composition(qtbot):
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()

    assert isinstance(panel.code_viewer, CodeViewerWidget)
    assert panel.text_edit is panel.code_viewer
    assert isinstance(panel.search_bar, ViewerSearchBar)
    assert isinstance(panel.status_bar, ViewerStatusBar)
    assert isinstance(panel.highlighter, PygmentsHighlighter)
    assert isinstance(panel.tail_watcher, FileTailWatcher)
    assert panel.search_bar.isHidden()
    assert panel.code_viewer.isReadOnly()


def test_text_panel_load_and_search(tmp_path, qtbot):
    f = tmp_path / "test.py"
    f.write_text("def foo():\n    return 100\ndef bar():\n    return 200\n", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))

    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)
    assert "def foo():" in panel.code_viewer.toPlainText()
    assert panel.status_bar.current_encoding.lower() in ("utf-8", "utf8", "ascii")

    # Search Bar activation and query
    panel.show_search_bar()
    assert panel.search_bar.isVisible() is True

    panel.search_bar.search_input.setText("return")
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/2", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Next / Prev search
    panel.find_next()
    assert panel.search_bar.match_label.text() == "2/2"
    cursor = panel.code_viewer.textCursor()
    assert cursor.selectedText() == "return"

    panel.find_prev()
    assert panel.search_bar.match_label.text() == "1/2"

    # Close search bar
    panel.search_bar.close_search()
    assert panel.search_bar.isHidden()
    panel.cleanup()


def test_text_panel_search_options_and_regex(tmp_path, qtbot):
    f = tmp_path / "sample.txt"
    f.write_text("Word word WORD word123", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)

    panel.show_search_bar()
    panel.search_bar.search_text = "word"
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/4", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Match case
    panel.search_bar.case_sensitive = True
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/2", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Whole word
    panel.search_bar.whole_word = True
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/1", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Regex mode
    panel.search_bar.case_sensitive = False
    panel.search_bar.whole_word = False
    panel.search_bar.is_regex = True
    panel.search_bar.search_text = r"\bword\d+"
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/1", timeout=DEFAULT_VIEWER_TIMEOUT)
    assert panel.code_viewer.textCursor().selectedText() == "word123"

    panel.cleanup()


def test_text_panel_cursor_and_selection_tracking(tmp_path, qtbot):
    f = tmp_path / "lines.txt"
    f.write_text("Line One\nLine Two\nLine Three\n", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Move cursor to line 2, column 3
    cursor = panel.code_viewer.textCursor()
    cursor.movePosition(cursor.MoveOperation.Down)
    cursor.movePosition(cursor.MoveOperation.Right, cursor.MoveMode.MoveAnchor, 2)
    panel.code_viewer.setTextCursor(cursor)

    assert "2" in panel.status_bar.pos_label.text()
    assert "3" in panel.status_bar.pos_label.text()

    # Select some text
    cursor.movePosition(cursor.MoveOperation.Right, cursor.MoveMode.KeepAnchor, 4)
    panel.code_viewer.setTextCursor(cursor)
    assert "4" in panel.status_bar.sel_label.text()

    panel.cleanup()


def test_text_panel_toggles_and_zoom(tmp_path, qtbot):
    f = tmp_path / "test.py"
    f.write_text("print('hello world')\n" * 10, encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Toggle word wrap
    assert panel.code_viewer.is_word_wrap_enabled is False
    panel.toggle_word_wrap()
    assert panel.code_viewer.is_word_wrap_enabled is True
    panel.toggle_word_wrap(False)
    assert panel.code_viewer.is_word_wrap_enabled is False

    # Toggle line numbers
    assert panel.code_viewer.line_numbers_visible is True
    panel.toggle_line_numbers()
    assert panel.code_viewer.line_numbers_visible is False
    panel.toggle_line_numbers(True)
    assert panel.code_viewer.line_numbers_visible is True

    # Font Zoom
    base_font_size = panel.code_viewer.font_point_size
    panel.zoom_in()
    assert panel.code_viewer.font_point_size == base_font_size + 1
    panel.zoom_out()
    assert panel.code_viewer.font_point_size == base_font_size
    panel.zoom_reset()
    assert panel.code_viewer.font_point_size == panel.code_viewer._default_font_size

    panel.cleanup()


def test_text_panel_hex_mode_toggle(tmp_path, qtbot):
    f = tmp_path / "binary.dat"
    f.write_bytes(b"ABCDEF\x00\x01\x02\x03\x04\x05")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))
    # Auto-detects null bytes -> hex mode
    qtbot.waitUntil(lambda: "00000000" in panel.code_viewer.toPlainText(), timeout=DEFAULT_VIEWER_TIMEOUT)
    assert panel._hex_mode is True

    # Toggle back to plain text mode
    panel.toggle_hex_mode(False)
    qtbot.waitUntil(lambda: not panel._hex_mode, timeout=DEFAULT_VIEWER_TIMEOUT)

    # Toggle back to hex mode
    panel.toggle_hex_mode(True)
    qtbot.waitUntil(lambda: panel._hex_mode and "00000000" in panel.code_viewer.toPlainText(), timeout=DEFAULT_VIEWER_TIMEOUT)

    panel.cleanup()


def test_text_panel_encoding_change(tmp_path, qtbot):
    # Chinese GBK text
    gbk_bytes = "你好世界".encode("gbk")
    f = tmp_path / "gbk.txt"
    f.write_bytes(gbk_bytes)

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f), encoding="gbk")
    qtbot.waitUntil(lambda: "你好世界" in panel.code_viewer.toPlainText(), timeout=DEFAULT_VIEWER_TIMEOUT)
    assert "gbk" in panel.status_bar.current_encoding.lower()

    # Change encoding via status bar signal or method
    panel.change_encoding("utf-8")
    qtbot.waitUntil(lambda: "utf-8" in panel.status_bar.current_encoding.lower(), timeout=DEFAULT_VIEWER_TIMEOUT)

    panel.cleanup()


def test_text_panel_tail_mode(tmp_path, qtbot):
    log_file = tmp_path / "app.log"
    log_file.write_text("Initial log entry\n", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(log_file))
    qtbot.waitUntil(lambda: "Initial log entry" in panel.code_viewer.toPlainText(), timeout=DEFAULT_VIEWER_TIMEOUT)

    # Enable Tail mode
    panel.toggle_tail_mode(True)
    assert panel.tail_watcher.is_tailing is True
    assert panel.status_bar.tail_label.isVisible() is True

    # Append new log line
    with open(log_file, "a", encoding="utf-8") as f:
        f.write("Appended log entry\n")
        f.flush()
    panel.tail_watcher.poll_now()

    qtbot.waitUntil(lambda: "Appended log entry" in panel.code_viewer.toPlainText(), timeout=DEFAULT_VIEWER_TIMEOUT)

    # File truncated / rotated
    log_file.write_text("Fresh new log after rotate\n", encoding="utf-8")
    panel.tail_watcher.poll_now()
    qtbot.waitUntil(lambda: "Fresh new log after rotate" in panel.code_viewer.toPlainText(), timeout=DEFAULT_VIEWER_TIMEOUT)

    # Disable Tail mode
    panel.toggle_tail_mode(False)
    assert panel.tail_watcher.is_tailing is False
    assert panel.status_bar.tail_label.isHidden() is True

    panel.cleanup()


def test_text_panel_goto_line_dialog(tmp_path, qtbot, monkeypatch):
    f = tmp_path / "doc.txt"
    f.write_text("\n".join(f"Line {i}" for i in range(1, 50)), encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Mock QInputDialog.getInt to return (25, True)
    monkeypatch.setattr(QInputDialog, "getInt", lambda *args, **kwargs: (25, True))
    panel.goto_line_dialog()

    assert panel.code_viewer.textCursor().blockNumber() == 24
    assert "25" in panel.status_bar.pos_label.text()

    panel.cleanup()


def test_text_panel_large_file_pagination(tmp_path, qtbot):
    big_file = tmp_path / "large.txt"
    # Create file > 1MB
    chunk_data = b"0123456789\n" * 120000  # ~1.3 MB
    big_file.write_bytes(chunk_data)

    panel = TextPanel()
    panel.auto_stream_threshold = 1 * 1024 * 1024  # Trigger pagination for test
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(big_file))

    qtbot.waitUntil(lambda: panel.nav_widget.isVisible(), timeout=DEFAULT_VIEWER_TIMEOUT)
    assert panel.next_btn.isEnabled() is True

    # Navigate next chunk
    panel._go_next()
    qtbot.waitUntil(lambda: panel.prev_btn.isEnabled(), timeout=DEFAULT_VIEWER_TIMEOUT)

    # Navigate prev chunk
    panel._go_prev()
    qtbot.waitUntil(lambda: not panel.prev_btn.isEnabled(), timeout=DEFAULT_VIEWER_TIMEOUT)

    panel.cleanup()


def test_text_panel_retranslate_ui(tmp_path, qtbot):
    f = tmp_path / "file.txt"
    f.write_text("Hello world", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)

    # Call retranslate_ui
    panel.retranslate_ui()
    assert panel.status_bar.pos_label.toolTip() != ""
    assert panel.search_bar.search_input.placeholderText() != ""

    panel.cleanup()


def test_text_panel_ini_file_view(tmp_path, qtbot):
    f = tmp_path / "config.ini"
    f.write_text("[Settings]\nTheme=Dark\nFontSize=14\n", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))

    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)
    assert "[Settings]" in panel.code_viewer.toPlainText()
    assert "Theme=Dark" in panel.code_viewer.toPlainText()
    assert not panel.is_hex_mode
    # Config files (.ini/.cfg/.conf/.properties) receive Pygments syntax highlighting
    assert panel.highlighter.document() is panel.code_viewer.document()
    assert panel.highlighter.current_language in ("ini", "cfg", "dosini")
    assert ".ini" in TextPanel.SUPPORTED_EXTENSIONS

    panel.cleanup()


def test_text_panel_utf16_ini_file(tmp_path, qtbot):
    f = tmp_path / "utf16_config.ini"
    # UTF-16 with BOM contains \x00 bytes between ASCII chars
    content = "[Section]\nKey=ValueWithUTF16\n"
    f.write_bytes(content.encode("utf-16"))

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))

    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)
    # Must be rendered as text, NOT forced to hex dump
    assert not panel.is_hex_mode
    assert "[Section]" in panel.code_viewer.toPlainText()
    assert "Key=ValueWithUTF16" in panel.code_viewer.toPlainText()

    panel.cleanup()


def test_text_panel_autodetect_chinese_gbk_readme_with_box_borders(tmp_path, qtbot):
    """Auto-detect Chinese GBK/GB18030 text with ▓ (\xa8\x88) borders and spaces (like temp/readme.txt)."""
    readme_text = (
        "▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓    多多软件站 www.ddooo.com 提供单机游戏和破解软件下载  ▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓    最安全绿色的软件下载网站，无病毒，无插件，无恶意代码     ▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓        软件如果加密，解压密码为：www.ddooo.com                ▓\r\n"
        "▓                                                                                            ▓\r\n"
        "▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓\r\n"
    )
    f = tmp_path / "readme.txt"
    f.write_bytes(readme_text.encode("gb18030"))

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(f))

    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=DEFAULT_VIEWER_TIMEOUT)
    loaded_text = panel.code_viewer.toPlainText()
    assert "多多软件站" in loaded_text
    assert "最安全绿色的软件下载网站" in loaded_text
    assert "解压密码为：www.ddooo.com" in loaded_text
    assert panel.status_bar.current_encoding.upper() in ("GB18030", "GBK")

    panel.cleanup()


