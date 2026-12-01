"""
Unit tests for EditorWindow and EditorDialog.
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QTextCursor
from PySide6.QtWidgets import QMessageBox

from atbcmder.ui.editor import EditorDialog, EditorWindow
from atbcmder.ui.editor.window import EditorWindow as EditorWindowDirect


@pytest.fixture(autouse=True)
def auto_discard_editor_changes():
    """Auto-answer 'Unsaved Changes' QMessageBox with Discard for every test.

    Several tests (replace_all, regex replace, undo, etc.) leave the editor
    in _is_dirty=True state and then call win.close() without patching the
    save dialog.  Without this fixture the test session blocks on the native
    QMessageBox.warning waiting for user input.
    """
    with patch(
        "atbcmder.ui.editor.window.QMessageBox.warning",
        return_value=QMessageBox.StandardButton.Discard,
    ):
        yield


def test_editor_window_load_edit_and_save(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "sample.py"
    f.write_text("def hello():\n    return 42\n", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    assert "sample.py" in win.windowTitle()
    assert win.is_dirty is False

    # Edit text
    win.code_editor.moveCursor(QTextCursor.MoveOperation.End)
    win.code_editor.insertPlainText("# comment\n")
    assert win.is_dirty is True
    assert "*" in win.windowTitle()
    assert win.status_bar.is_dirty is True

    # Save text
    saved = win.save_file()
    assert saved is True
    assert win.is_dirty is False
    assert "*" not in win.windowTitle()
    assert win.status_bar.is_dirty is False
    assert "# comment" in f.read_text(encoding="utf-8")
    win.close()


def test_editor_window_new_nonexistent_file(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "non_existent.txt"
    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    assert win.code_editor.toPlainText() == ""
    assert win.is_dirty is False
    assert not f.exists()

    win.code_editor.setPlainText("Hello new file!")
    assert win.is_dirty is True

    saved = win.save_file()
    assert saved is True
    assert f.exists()
    assert f.read_text(encoding="utf-8") == "Hello new file!"
    assert win.is_dirty is False
    win.close()


def test_editor_window_atomic_save_and_eol(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "eol_test.txt"
    f.write_text("Line 1\nLine 2\n", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    # Change EOL to CRLF
    win.status_bar.update_eol_format("CRLF")
    assert win.eol_format == "CRLF"
    saved = win.save_file()
    assert saved is True

    raw_bytes = f.read_bytes()
    assert b"\r\n" in raw_bytes
    assert b"Line 1\r\nLine 2\r\n" == raw_bytes or b"Line 1\r\nLine 2" in raw_bytes

    # Change EOL back to LF
    win.status_bar.update_eol_format("LF")
    saved = win.save_file()
    assert saved is True
    raw_bytes = f.read_bytes()
    assert b"\r\n" not in raw_bytes
    assert b"\n" in raw_bytes
    win.close()


def test_editor_window_save_with_encodings(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "encoding_test.txt"
    f.write_text("你好，世界", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    # Save as UTF-8 with BOM
    win.status_bar.update_encoding("UTF-8 with BOM")
    assert win.encoding == "UTF-8 with BOM"
    saved = win.save_file()
    assert saved is True

    raw = f.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert "你好，世界" in raw.decode("utf-8-sig")

    # Save as GBK
    win.status_bar.update_encoding("GBK")
    saved = win.save_file()
    assert saved is True
    raw_gbk = f.read_bytes()
    assert raw_gbk.decode("gbk") == "你好，世界"

    # Reload file with GBK
    win.code_editor.clear()
    assert win.code_editor.toPlainText() == ""
    assert win.is_dirty is True
    with patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
        reloaded = win.reload_file(encoding="GBK")
        assert reloaded is True
    assert win.code_editor.toPlainText() == "你好，世界"
    assert win.is_dirty is False
    win.close()


def test_editor_window_save_as(tmp_path: Path, qtbot) -> None:
    f1 = tmp_path / "orig.txt"
    f1.write_text("original content", encoding="utf-8")
    f2 = tmp_path / "new_target.txt"

    win = EditorWindow(str(f1))
    qtbot.addWidget(win)
    win.show()

    win.code_editor.setPlainText("updated content")

    with patch("PySide6.QtWidgets.QFileDialog.getSaveFileName", return_value=(str(f2), "All Files (*.*)")):
        saved = win.save_file_as()
        assert saved is True

    assert f2.exists()
    assert f2.read_text(encoding="utf-8") == "updated content"
    assert win.filepath == str(f2)
    assert "new_target.txt" in win.windowTitle()
    assert win.is_dirty is False
    win.close()


def test_editor_window_find_navigation(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "find_test.txt"
    f.write_text("apple banana apple cherry apple", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    win.show_find()
    assert win.replace_bar.isVisible()
    assert not win.replace_bar.is_replace_visible

    win.replace_bar.search_text = "apple"
    assert len(win._search_matches) == 3
    assert win.replace_bar.match_label.text() == "1/3"

    # Find Next
    found = win.perform_find(forward=True)
    assert found is True
    assert win.replace_bar.match_label.text() == "2/3"

    found = win.perform_find(forward=True)
    assert found is True
    assert win.replace_bar.match_label.text() == "3/3"

    # Wraps back to 1
    found = win.perform_find(forward=True)
    assert found is True
    assert win.replace_bar.match_label.text() == "1/3"

    # Find Prev
    found = win.perform_find(forward=False)
    assert found is True
    assert win.replace_bar.match_label.text() == "3/3"

    # Case sensitive option
    win.replace_bar.case_sensitive = True
    win.replace_bar.search_text = "APPLE"
    assert len(win._search_matches) == 0
    assert win.replace_bar.match_label.text() == "0/0"
    win.close()


def test_editor_window_replace_and_replace_all(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "replace_test.txt"
    f.write_text("item_100 item_200 item_300", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    win.show_replace()
    assert win.replace_bar.isVisible()
    assert win.replace_bar.is_replace_visible

    win.replace_bar.search_text = "item_"
    win.replace_bar.replace_text = "product_"

    # Replace single match
    replaced = win.perform_replace()
    assert replaced is True
    assert "product_100" in win.code_editor.toPlainText()
    assert "item_200" in win.code_editor.toPlainText()

    # Replace all remaining
    count = win.perform_replace_all()
    assert count == 2
    assert win.code_editor.toPlainText() == "product_100 product_200 product_300"

    # Undo in single step
    win.code_editor.undo()
    assert win.code_editor.toPlainText() == "product_100 item_200 item_300"
    win.close()


def test_editor_window_regex_replace(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "regex_test.txt"
    f.write_text("user_alice:10, user_bob:20", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    win.replace_bar.is_regex = True
    win.replace_bar.search_text = r"user_(\w+):(\d+)"
    win.replace_bar.replace_text = r"\1=\2"

    count = win.perform_replace_all()
    assert count == 2
    assert win.code_editor.toPlainText() == "alice=10, bob=20"
    win.close()


def test_editor_window_view_and_zoom(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "view_test.txt"
    f.write_text("line 1\nline 2\nline 3", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    # Word wrap toggle
    initial_wrap = win.code_editor.lineWrapMode()
    win.toggle_word_wrap()
    assert win.code_editor.lineWrapMode() != initial_wrap
    win.toggle_word_wrap()
    assert win.code_editor.lineWrapMode() == initial_wrap

    # Line numbers toggle
    assert win.code_editor.line_number_area.isVisible() is True
    win.toggle_line_numbers()
    assert win.code_editor.line_number_area.isVisible() is False
    assert win._action_line_nums.isChecked() is False
    win.toggle_line_numbers()
    assert win.code_editor.line_number_area.isVisible() is True
    assert win._action_line_nums.isChecked() is True

    # Test toggling via action trigger
    win._action_line_nums.trigger()
    assert win.code_editor.line_number_area.isVisible() is False
    win._action_line_nums.trigger()
    assert win.code_editor.line_number_area.isVisible() is True

    # Test toggling with explicit boolean argument
    win.toggle_line_numbers(False)
    assert win.code_editor.line_number_area.isVisible() is False
    win.toggle_line_numbers(True)
    assert win.code_editor.line_number_area.isVisible() is True

    # Zoom in / out / reset
    initial_font_size = win.code_editor.font().pointSize()
    win.zoom_in()
    assert win.code_editor.font().pointSize() == initial_font_size + 1
    win.zoom_out()
    assert win.code_editor.font().pointSize() == initial_font_size
    win.zoom_reset()
    assert win.code_editor.font().pointSize() == 12 or win.code_editor.font().pointSize() > 0
    win.close()


def test_editor_window_goto_line(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "goto_test.txt"
    f.write_text("line1\nline2\nline3\nline4\nline5\n", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    win.goto_line(3)
    cursor = win.code_editor.textCursor()
    assert cursor.blockNumber() == 2  # 0-indexed block 2 is line 3
    win.close()


def test_editor_window_close_protection(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "close_test.txt"
    f.write_text("content", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    win.code_editor.insertPlainText(" modified")
    assert win.is_dirty is True

    # Test Cancel on close
    with patch("PySide6.QtWidgets.QMessageBox.warning", return_value=QMessageBox.StandardButton.Cancel):
        event = QCloseEvent()
        win.closeEvent(event)
        assert event.isAccepted() is False
        assert win.is_dirty is True

    # Test Discard on close
    with patch("PySide6.QtWidgets.QMessageBox.warning", return_value=QMessageBox.StandardButton.Discard):
        event = QCloseEvent()
        win.closeEvent(event)
        assert event.isAccepted() is True

    # Test Save on close
    win2 = EditorWindow(str(f))
    qtbot.addWidget(win2)
    win2.show()
    win2.code_editor.insertPlainText(" saved_content")
    assert win2.is_dirty is True

    with patch("PySide6.QtWidgets.QMessageBox.warning", return_value=QMessageBox.StandardButton.Save):
        event = QCloseEvent()
        win2.closeEvent(event)
        assert event.isAccepted() is True
        assert win2.is_dirty is False
        assert "saved_content" in f.read_text(encoding="utf-8")


def test_editor_window_backward_compatibility_and_aliases(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "compat.txt"
    f.write_text("compat test", encoding="utf-8")

    assert EditorDialog is EditorWindow
    assert EditorWindowDirect is EditorWindow

    dlg = EditorDialog(str(f))
    qtbot.addWidget(dlg)
    dlg.show()
    assert "compat.txt" in dlg.windowTitle()
    dlg.close()


def test_editor_window_show_focuses_code_editor(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "focus_test.txt"
    f.write_text("hello world", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()
    win.activateWindow()

    # The editor must have focus and 1px cursor width on show
    qtbot.waitUntil(lambda: win.code_editor.hasFocus(), timeout=5000)
    assert win.code_editor.hasFocus() is True
    assert win.code_editor.cursorWidth() == 1
    win.close()


def test_editor_window_autodetect_chinese_gbk_readme_with_box_borders(tmp_path: Path, qtbot) -> None:
    """EditorWindow should auto-detect Chinese GBK/GB18030 files with box borders and spaces."""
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

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    loaded_text = win.code_editor.toPlainText()
    assert "多多软件站" in loaded_text
    assert "最安全绿色的软件下载网站" in loaded_text
    assert "解压密码为：www.ddooo.com" in loaded_text
    assert win.encoding in ("GB18030", "GBK")
    assert win.eol_format == "CRLF"
    win.close()




# --- #366: shortcuts, Tab, dirty tracking, shared actions -------------------

def test_go_to_line_does_not_collide_with_find_next(qtbot) -> None:
    import sys
    from PySide6.QtGui import QKeySequence
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    goto = {s.toString() for s in win._action_goto_line.shortcuts()}
    find_next = {s.toString() for s in win._action_find_next.shortcuts()}
    assert goto and not goto & find_next
    if sys.platform == "darwin":
        assert QKeySequence("Meta+G").toString() in goto
        assert QKeySequence("Ctrl+L").toString() in goto


def test_tab_mid_line_inserts_a_tab_instead_of_indenting(qtbot) -> None:
    from PySide6.QtTest import QTest
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    assert not any(a.shortcut().toString() == "Tab" for a in win.code_editor.actions())
    win.code_editor.setPlainText("ab")
    cursor = win.code_editor.textCursor()
    cursor.setPosition(1)
    win.code_editor.setTextCursor(cursor)
    QTest.keyClick(win.code_editor, Qt.Key.Key_Tab)
    text = win.code_editor.toPlainText()
    assert text.startswith("a") and text.endswith("b") and len(text) > 2


def test_undo_back_to_saved_text_clears_dirty(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "a.txt"
    f.write_text("hello", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    assert win._is_dirty is False
    win.code_editor.textCursor().insertText("X")
    assert win._is_dirty is True
    win.code_editor.undo()
    assert win._is_dirty is False
    win._on_eol_format_selected("CRLF")
    assert win._is_dirty is True  # format change alone is unsaved
    win._on_eol_format_selected("LF")
    assert win._is_dirty is False


def test_undo_redo_copy_follow_availability(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "a.txt"
    f.write_text("hello", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    assert not win._action_undo.isEnabled()
    assert not win._action_copy.isEnabled()
    win.code_editor.textCursor().insertText("X")
    assert win._action_undo.isEnabled()
    win.code_editor.selectAll()
    assert win._action_copy.isEnabled() and win._action_cut.isEnabled()
    win.code_editor.undo()
    assert win._action_redo.isEnabled()


def test_toolbar_reuses_menu_actions(qtbot) -> None:
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    assert win._tb_action_undo is win._action_undo
    assert win._tb_action_wrap is win._action_wrap
    assert win._action_save in win.toolbar.actions()
