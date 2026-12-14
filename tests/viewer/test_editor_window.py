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
    assert win._action_diff_unsaved in win.toolbar.actions()


# --- #378: watcher, diff, status controls, read-only, search, macOS polish --

def test_external_change_watcher_modify_atomic_delete_and_self_save(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "watched.txt"
    f.write_text("v1\n", encoding="utf-8")

    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    win.show()
    assert win.external_change_banner.isVisible() is False

    # 1. Self-save must NOT trigger the external change banner
    win.code_editor.setPlainText("v2 self-saved\n")
    assert win.save_file() is True
    win._file_watcher._on_self_save_cooldown_done()
    win._file_watcher.check_now()
    assert win.external_change_banner.isVisible() is False

    # 2. External atomic-replace save triggers modified banner
    tmp_ext = tmp_path / "watched.tmp"
    tmp_ext.write_text("v3 external atomic content\n", encoding="utf-8")
    os.replace(tmp_ext, f)
    win._file_watcher.check_now()
    assert win.external_change_banner.isVisible() is True
    assert win.external_change_banner.mode == "modified"
    assert win.external_change_banner.reload_btn.isEnabled() is True
    assert win.external_change_banner.diff_btn.isEnabled() is True

    # Ignore dismisses banner and acknowledges current stat
    win.external_change_banner.ignore_btn.click()
    assert win.external_change_banner.isVisible() is False
    win._file_watcher.check_now()
    assert win.external_change_banner.isVisible() is False

    # Subsequent external modification re-shows banner; Reload loads new text
    f.write_text("v4 reloaded content\n", encoding="utf-8")
    win._file_watcher.check_now()
    assert win.external_change_banner.isVisible() is True
    win.external_change_banner.reload_btn.click()
    assert win.external_change_banner.isVisible() is False
    assert win.code_editor.toPlainText() == "v4 reloaded content\n"

    # 3. External deletion shows deleted notice with Reload & Diff disabled
    f.unlink()
    win._file_watcher.check_now()
    assert win.external_change_banner.isVisible() is True
    assert win.external_change_banner.mode == "deleted"
    assert win.external_change_banner.reload_btn.isEnabled() is False
    assert win.external_change_banner.diff_btn.isEnabled() is False

    # Saving recreates the deleted file and dismisses banner
    assert win.save_file() is True
    assert f.exists()
    assert win.external_change_banner.isVisible() is False

    # 4. Closing cleans up watcher
    win.close()
    assert win._file_watcher.watched_path == ""
    assert win._file_watcher.watcher.files() == []
    assert win._file_watcher.watcher.directories() == []


def test_external_file_watcher_stop_recovers_from_stale_kqueue_entries(
    tmp_path: Path, qtbot, monkeypatch
) -> None:
    """stop() resets QFileSystemWatcher if macOS kqueue leaves unremoved stale paths."""
    from atbcmder.ui.editor.file_watcher_banner import ExternalFileWatcher

    f = tmp_path / "stale.txt"
    f.write_text("hello\n", encoding="utf-8")

    fw = ExternalFileWatcher()
    fw.watch(str(f))
    assert str(f.resolve()) in fw.watcher.files() or str(f) in fw.watcher.files()

    # Simulate macOS kqueue race: background thread evicted the unlinked inode
    # before the queued _q_fileChanged ran, so removePaths() fails to remove it.
    stale_watcher = fw.watcher
    monkeypatch.setattr(stale_watcher, "removePaths", lambda paths: list(paths))

    fw.stop()

    assert fw.watched_path == ""
    assert fw.watcher is not stale_watcher
    assert fw.watcher.files() == []
    assert fw.watcher.directories() == []

    # Fresh watcher still functions for subsequent watches.
    fw.watch(str(f))
    assert fw.watcher.files() != []
    fw.stop()
    assert fw.watcher.files() == []
    assert fw.watcher.directories() == []


def test_diff_unsaved_changes_and_banner_diff(tmp_path: Path, qtbot) -> None:
    from atbcmder.ui.diff_viewer import DiffViewerDialog

    # Untitled buffer -> informs user
    untitled = EditorWindowDirect("")
    qtbot.addWidget(untitled)
    infos: list[str] = []
    with patch("atbcmder.ui.editor.window.QMessageBox.information", side_effect=lambda _p, _t, msg: infos.append(msg)):
        assert untitled.diff_unsaved_changes() is None
    assert len(infos) == 1
    untitled.close()

    # File with no changes -> informs user
    f = tmp_path / "diff_me.py"
    f.write_text("a = 1\nb = 2\n", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    win.show()
    infos.clear()
    with patch("atbcmder.ui.editor.window.QMessageBox.information", side_effect=lambda _p, _t, msg: infos.append(msg)):
        assert win.diff_unsaved_changes() is None
    assert len(infos) == 1
    assert win._diff_temp_files == set()

    # Unsaved local edit -> opens DiffViewerDialog and cleans up temp file on close
    win.code_editor.setPlainText("a = 1\nb = 999\n")
    dlg = win.diff_unsaved_changes()
    assert isinstance(dlg, DiffViewerDialog)
    assert len(win._diff_temp_files) == 1
    tmp_diff_path = next(iter(win._diff_temp_files))
    assert os.path.exists(tmp_diff_path)
    assert dlg._editor_right.isReadOnly() is True
    assert "999" in dlg._editor_right.toPlainText()
    assert "2" in dlg._editor_left.toPlainText()

    dlg.close()
    qtbot.waitUntil(lambda: not os.path.exists(tmp_diff_path), timeout=2000)
    assert win._diff_temp_files == set()

    # External modification -> banner Diff button opens DiffViewerDialog
    assert win.save_file() is True
    win._file_watcher._on_self_save_cooldown_done()
    f.write_text("a = 1\nb = 7777\n", encoding="utf-8")
    win._file_watcher.check_now()
    assert win.external_change_banner.isVisible() is True
    win.external_change_banner.diff_btn.click()
    assert len(win._diff_dialogs) >= 1
    banner_dlg = win._diff_dialogs[-1]
    assert "7777" in banner_dlg._editor_left.toPlainText()
    assert "999" in banner_dlg._editor_right.toPlainText()
    banner_dlg.close()

    # Deleted file on disk -> informs user
    f.unlink()
    infos.clear()
    with patch("atbcmder.ui.editor.window.QMessageBox.information", side_effect=lambda _p, _t, msg: infos.append(msg)):
        assert win.diff_unsaved_changes() is None
    assert len(infos) == 1
    win.close()


def test_status_bar_language_indent_and_readonly_toggle(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "script.py"
    f.write_text("x = 1\n", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    win.show()

    # Initial auto-detected language
    assert "Python" in win.status_bar.language_btn.text()

    # Override to JavaScript via status bar
    win.status_bar._on_language_action_triggered("javascript")
    assert win.code_editor.highlighter.current_language in ("javascript", "js")
    assert "JavaScript" in win.status_bar.language_btn.text()

    # Override to Plain Text
    win.status_bar._on_language_action_triggered("text")
    assert win.code_editor.highlighter.current_language == "text"
    assert "Plain Text" in win.status_bar.language_btn.text()

    # Back to Auto restores Python
    win.status_bar._on_language_action_triggered("auto")
    assert win.code_editor.highlighter.current_language in ("python", "py")

    # Indent switcher updates code_editor
    win.status_bar._on_indent_style_triggered(False)
    win.status_bar._on_indent_width_triggered(2)
    assert win.code_editor.use_spaces is False
    assert win.code_editor.tab_size == 2

    # Read-Only toggle disables editing & line actions and shows badge
    assert win.code_editor.isReadOnly() is False
    assert win.status_bar.is_read_only is False
    win.toggle_read_only(True)
    assert win.code_editor.isReadOnly() is True
    assert win.status_bar.is_read_only is True
    assert win._action_read_only.isChecked() is True
    assert win._action_duplicate_line.isEnabled() is False
    assert win._action_toggle_comment.isEnabled() is False
    win.toggle_read_only(False)
    assert win.code_editor.isReadOnly() is False
    assert win.status_bar.is_read_only is False
    assert win._action_duplicate_line.isEnabled() is True

    # Archive read-only cannot be unlocked
    win.set_archive_read_only()
    assert win.toggle_read_only(False) is True
    assert win.code_editor.isReadOnly() is True
    assert win._action_read_only.isEnabled() is False
    win.close()


def test_debounced_search_and_find_in_selection(tmp_path: Path, qtbot) -> None:
    from PySide6.QtTest import QTest

    f = tmp_path / "search_sel.txt"
    f.write_text("foo one\n🚀 foo two\nfoo three\nfoo four\n", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    win.show()
    win.replace_bar.debounce_ms = 80

    # Debounced live typing
    win.show_find()
    win.replace_bar.search_input.clear()
    QTest.keyClicks(win.replace_bar.search_input, "foo")
    assert win._search_matches == []  # still debouncing
    qtbot.waitUntil(lambda: len(win._search_matches) == 4, timeout=1000)
    assert win.replace_bar.match_label.text() == "1/4"

    # Select middle two lines ("🚀 foo two\nfoo three") and enable In Selection
    win.replace_bar.close_bar()
    text = win.code_editor.toPlainText()
    # Compute UTF-16 offsets for lines 2..3
    line1_len = len("foo one\n")
    sel_text = "🚀 foo two\nfoo three"
    sel_u16_len = sum(2 if ord(ch) > 0xFFFF else 1 for ch in sel_text)
    c = win.code_editor.textCursor()
    c.setPosition(line1_len)
    c.setPosition(line1_len + sel_u16_len, QTextCursor.MoveMode.KeepAnchor)
    win.code_editor.setTextCursor(c)

    win.show_replace()
    win.replace_bar.in_selection = True
    win.replace_bar.search_text = "foo"
    win.replace_bar.replace_text = "BAR"

    # Only the 2 matches inside the selection are found
    assert len(win._search_matches) == 2
    assert win.replace_bar.match_label.text() == "1/2"

    # Replace All operates strictly within the selection
    replaced = win.perform_replace_all()
    assert replaced == 2
    assert win.code_editor.toPlainText() == "foo one\n🚀 BAR two\nBAR three\nfoo four\n"
    win.close()


def test_macos_proxy_icon_window_modified_and_whitespace_action(tmp_path: Path, qtbot) -> None:
    # Untitled window has empty windowFilePath
    untitled = EditorWindowDirect("")
    qtbot.addWidget(untitled)
    assert untitled.windowFilePath() == ""
    assert untitled.isWindowModified() is False
    untitled.close()

    f = tmp_path / "polish.py"
    f.write_text("print(1)\n", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    win.show()

    assert os.path.samefile(win.windowFilePath(), str(f))
    assert win.isWindowModified() is False
    assert "[*]" not in win.windowTitle()

    # Modifying sets windowModified and adds [*] placeholder
    win.code_editor.textCursor().insertText("# edit\n")
    assert win.is_dirty is True
    assert win.isWindowModified() is True
    assert "[*]" in win.windowTitle()

    # Saving clears windowModified
    assert win.save_file() is True
    assert win.isWindowModified() is False
    assert "[*]" not in win.windowTitle()

    # View menu whitespace toggle
    assert win.code_editor.show_whitespace is False
    win._action_show_whitespace.trigger()
    assert win.code_editor.show_whitespace is True
    win._action_show_whitespace.trigger()
    assert win.code_editor.show_whitespace is False
    win.close()


def test_diff_unsaved_changes_cleans_up_temp_file_on_diff_error(tmp_path: Path, qtbot) -> None:
    import tempfile

    f = tmp_path / "fail_diff.py"
    f.write_text("x = 1\n", encoding="utf-8")
    win = EditorWindowDirect(str(f))
    qtbot.addWidget(win)
    win.code_editor.setPlainText("x = 2\n")

    created_paths: list[str] = []
    real_ntf = tempfile.NamedTemporaryFile

    def _tracking_ntf(*args, **kwargs):
        fh = real_ntf(*args, **kwargs)
        created_paths.append(fh.name)
        return fh

    errors: list[str] = []
    with (
        patch("atbcmder.ui.editor.window.tempfile.NamedTemporaryFile", side_effect=_tracking_ntf),
        patch("atbcmder.ui.editor.window.TextDiffer.diff_files", side_effect=OSError("disk read failed")),
        patch("atbcmder.ui.editor.window.QMessageBox.critical", side_effect=lambda _p, _t, msg: errors.append(msg)),
    ):
        assert win.diff_unsaved_changes() is None

    assert len(errors) == 1
    assert len(created_paths) == 1
    assert not os.path.exists(created_paths[0])
    assert win._diff_temp_files == set()
    win.close()


def _show_active(win, qtbot) -> None:
    """Window shortcuts only fire while their window is the active one."""
    from PySide6.QtWidgets import QApplication
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is win)


def _press_replace_shortcut(widget) -> None:
    from PySide6.QtTest import QTest
    QTest.keyClick(
        widget, Qt.Key.Key_H,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )


def test_replace_shortcut_is_shift_cmd_h_on_macos(qtbot, monkeypatch) -> None:
    from PySide6.QtGui import QKeySequence
    monkeypatch.setattr("atbcmder.ui.editor.window.sys.platform", "darwin")
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    # Qt's "Ctrl" is ⌘ on macOS, so this is ⇧⌘H (not ⌘H, which hides the app).
    assert win._action_replace.shortcut() == QKeySequence("Ctrl+Shift+H")
    assert not win._action_replace.shortcut().isEmpty()


def test_replace_shortcut_keeps_standard_key_off_macos(qtbot, monkeypatch) -> None:
    from PySide6.QtGui import QKeySequence
    monkeypatch.setattr("atbcmder.ui.editor.window.sys.platform", "linux")
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    assert win._action_replace.shortcuts() == QKeySequence.keyBindings(QKeySequence.StandardKey.Replace)


def test_replace_shortcut_opens_replace_from_editor_and_find_bar(qtbot, monkeypatch) -> None:
    monkeypatch.setattr("atbcmder.ui.editor.window.sys.platform", "darwin")
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    _show_active(win, qtbot)
    win.code_editor.setPlainText("alpha beta alpha")

    win.code_editor.setFocus()
    _press_replace_shortcut(win.code_editor)
    assert win.replace_bar.isVisible() and win.replace_bar.is_replace_visible

    # From the Find bar, the shortcut expands Find into Replace.
    win.replace_bar.close_bar()
    win.show_find()
    assert not win.replace_bar.is_replace_visible
    _press_replace_shortcut(win.replace_bar.search_input)
    assert win.replace_bar.is_replace_visible


def test_replace_shortcut_ignored_when_read_only(qtbot, monkeypatch) -> None:
    monkeypatch.setattr("atbcmder.ui.editor.window.sys.platform", "darwin")
    win = EditorWindowDirect("")
    qtbot.addWidget(win)
    _show_active(win, qtbot)
    win.code_editor.setPlainText("alpha")
    win.toggle_read_only(True)
    assert not win._action_replace.isEnabled()

    win.code_editor.setFocus()
    _press_replace_shortcut(win.code_editor)
    assert not win.replace_bar.is_replace_visible
    # Called directly while read-only, Replace falls back to Find.
    win.show_replace()
    assert win.replace_bar.isVisible() and not win.replace_bar.is_replace_visible
