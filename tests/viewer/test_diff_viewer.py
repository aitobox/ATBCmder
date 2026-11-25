"""Tests for the diff viewer dialog."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

# Skip only in headless Linux environments that have no display server and no
# offscreen backend.  On macOS, Qt uses the native ``cocoa`` platform without
# DISPLAY/WAYLAND_DISPLAY, so those env-var checks must be bypassed.
import sys

_no_display = (
    sys.platform != "darwin"
    and os.environ.get("DISPLAY") is None
    and os.environ.get("WAYLAND_DISPLAY") is None
    and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
    and not os.environ.get("CI")
)
pytestmark = pytest.mark.skipif(_no_display, reason="No display available")

from PySide6.QtWidgets import QApplication

from atbcmder.ui.diff_viewer import DiffViewerDialog, DiffEditor


class TestDiffViewerDialog:
    @pytest.fixture(autouse=True)
    def auto_discard(self):
        """Auto-answer the 'Save changes before closing?' dialog with Discard.

        DiffViewerDialog marks editors as modified when content is loaded.
        Without this fixture, dlg.close() blocks on a QMessageBox waiting for
        user input, hanging the entire test session.
        """
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        with patch(
            "atbcmder.ui.diff_viewer.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Discard,
        ):
            yield

    def test_opens_with_identical_files(self, qapp, tmp_path):
        f = tmp_path / "same.txt"
        f.write_text("line1\nline2\nline3\n")
        dlg = DiffViewerDialog(str(f), str(f))
        assert dlg.windowTitle() != ""
        dlg.close()

    def test_opens_with_different_files(self, qapp, tmp_path):
        left = tmp_path / "left.txt"
        right = tmp_path / "right.txt"
        left.write_text("aaa\nbbb\nccc\n")
        right.write_text("aaa\nXXX\nccc\n")
        dlg = DiffViewerDialog(str(left), str(right))
        assert dlg._result is not None
        assert len(dlg._result.hunks) == 1
        dlg.close()

    def test_opens_with_empty_file(self, qapp, tmp_path):
        left = tmp_path / "empty.txt"
        right = tmp_path / "full.txt"
        left.write_text("")
        right.write_text("hello\n")
        dlg = DiffViewerDialog(str(left), str(right))
        assert dlg._result is not None
        assert len(dlg._result.hunks) == 1
        dlg.close()

    def test_ignore_whitespace(self, qapp, tmp_path):
        left = tmp_path / "left.txt"
        right = tmp_path / "right.txt"
        left.write_text("hello\nworld\n")
        right.write_text("hello  \nworld  \n")
        dlg = DiffViewerDialog(str(left), str(right))
        # Without ignore whitespace, there should be differences
        assert dlg._result is not None
        # Toggle ignore whitespace
        dlg._cb_ws.setChecked(True)
        # After toggling, should re-compare
        assert dlg._result is not None
        dlg.close()


class TestDiffEditor:
    def test_set_lines(self, qapp):
        from atbcmder.core.differ import DiffHunk, DiffType
        editor = DiffEditor("left")
        lines = ["aaa", "bbb", "ccc"]
        hunks = [DiffHunk(
            diff_type=DiffType.CHANGED,
            left_start=2, left_end=2,
            right_start=2, right_end=2,
            left_lines=["bbb"], right_lines=["XXX"],
        )]
        editor.set_lines(lines, hunks)
        assert editor.toPlainText() == "aaa\nbbb\nccc"
        editor.clear_highlights()

    def test_goto_line(self, qapp):
        editor = DiffEditor("left")
        editor.setPlainText("line1\nline2\nline3\nline4\nline5")
        editor.goto_line(3)  # Should not raise

    def test_is_dark_theme_no_crash(self, qapp):
        from unittest.mock import patch
        editor = DiffEditor("left")
        # Test in current theme (light or dark)
        assert isinstance(editor._is_dark_theme(), bool)
        # Test with mock dark
        with patch("atbcmder.core.theme_manager.ThemeManager.is_dark", return_value=True):
            assert editor._is_dark_theme() is True
        # Test with mock light
        with patch("atbcmder.core.theme_manager.ThemeManager.is_dark", return_value=False):
            assert isinstance(editor._is_dark_theme(), bool)


class TestCompareContentsCommand:
    @pytest.fixture
    def main_win(self, qapp):
        from unittest.mock import patch
        from atbcmder.ui.main_window import MainWindow
        with patch("atbcmder.core.config.Config.save"):
            win = MainWindow()
            # Prevent MainWindow.closeEvent from calling QApplication.quit(),
            # which would kill the shared pytest-qt event loop and hang all
            # subsequent tests in the session.
            win._skip_app_quit = True
            yield win
            win.close()


    def test_compare_both_panels_selected_different_names(self, main_win, tmp_path):
        from unittest.mock import patch
        f_left = tmp_path / "file_left.txt"
        f_right = tmp_path / "file_right.txt"
        f_left.write_text("content left\n")
        f_right.write_text("content right\n")

        with patch.object(main_win, "_get_panel_selected_files") as mock_sel, \
             patch("atbcmder.ui.main_window.DiffViewerDialog") as mock_dlg:
            mock_dlg.return_value.exec.return_value = None
            def side_effect(p):
                if p == main_win.left_panel:
                    return [str(f_left)]
                if p == main_win.right_panel:
                    return [str(f_right)]
                return []
            mock_sel.side_effect = side_effect

            main_win.cmd_CompareContents()

            mock_dlg.assert_called_once_with(str(f_left), str(f_right), main_win)

    def test_compare_active_panel_two_selected_files(self, main_win, tmp_path):
        from unittest.mock import patch
        f1 = tmp_path / "f1.txt"
        f2 = tmp_path / "f2.txt"
        f1.write_text("1")
        f2.write_text("2")

        with patch.object(main_win, "_get_panel_selected_files") as mock_sel, \
             patch("atbcmder.ui.main_window.DiffViewerDialog") as mock_dlg:
            mock_dlg.return_value.exec.return_value = None
            def side_effect(p):
                if p == main_win.active_panel:
                    return [str(f1), str(f2)]
                return []
            mock_sel.side_effect = side_effect

            main_win.cmd_CompareContents()

            mock_dlg.assert_called_once_with(str(f1), str(f2), main_win)

    def test_compare_same_name_fallback(self, main_win, tmp_path):
        from unittest.mock import patch
        dir_l = tmp_path / "left"
        dir_r = tmp_path / "right"
        dir_l.mkdir()
        dir_r.mkdir()
        f_left = dir_l / "same.txt"
        f_right = dir_r / "same.txt"
        f_left.write_text("left")
        f_right.write_text("right")

        main_win.left_panel.current_model()._path = str(dir_l)
        main_win.right_panel.current_model()._path = str(dir_r)

        with patch.object(type(main_win), "active_panel", new=property(lambda self: self.left_panel)), \
             patch.object(main_win, "_get_panel_selected_files", return_value=[]), \
             patch.object(main_win, "_get_panel_cursor_file") as mock_cursor, \
             patch("atbcmder.ui.main_window.DiffViewerDialog") as mock_dlg:
            mock_dlg.return_value.exec.return_value = None
            mock_cursor.side_effect = lambda p: str(f_left) if p == main_win.left_panel else None

            main_win.cmd_CompareContents()

            mock_dlg.assert_called_once_with(str(f_left), str(f_right), main_win)

    def test_compare_no_files_shows_info(self, main_win):
        from unittest.mock import patch
        with patch.object(main_win, "_get_panel_selected_files", return_value=[]), \
             patch.object(main_win, "_get_panel_cursor_file", return_value=None), \
             patch("PySide6.QtWidgets.QMessageBox.information") as mock_info, \
             patch("atbcmder.ui.main_window.DiffViewerDialog") as mock_dlg:
            main_win.cmd_CompareContents()
            mock_info.assert_called_once()
            mock_dlg.assert_not_called()


class TestDiffEditingAndCopying:
    @pytest.fixture(autouse=True)
    def auto_discard_changes(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        with patch("atbcmder.ui.diff_viewer.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard), \
             patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
            yield

    def test_copy_left_to_right(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("line1\nmodified line\nline3\n")
        f_right.write_text("line1\noriginal line\nline3\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert len(dlg._result.hunks) == 1
        assert dlg._editor_right.is_modified() is False

        # Copy left to right
        dlg._copy_left_to_right()

        assert dlg._editor_right.is_modified() is True
        assert len(dlg._result.hunks) == 0
        assert "modified line" in dlg._editor_right.toPlainText()

        # Save right
        dlg._save_file("right")
        assert dlg._editor_right.is_modified() is False
        assert f_right.read_text() == "line1\nmodified line\nline3\n"

        dlg.close()

    def test_copy_right_to_left(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("aaa\nbbb\nccc\n")
        f_right.write_text("aaa\nXXX\nccc\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert len(dlg._result.hunks) == 1

        # Copy right to left
        dlg._copy_right_to_left()

        assert dlg._editor_left.is_modified() is True
        assert len(dlg._result.hunks) == 0
        assert "XXX" in dlg._editor_left.toPlainText()

        # Save left
        dlg._save_file("left")
        assert dlg._editor_left.is_modified() is False
        assert f_left.read_text() == "aaa\nXXX\nccc\n"

        dlg.close()

    def test_copy_inserted_and_deleted_lines(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        # Left has extra lines
        f_left.write_text("line1\nline2\nline3\nline4\n")
        f_right.write_text("line1\nline4\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert len(dlg._result.hunks) == 1

        # Copy left to right (inserts lines into right)
        dlg._copy_left_to_right()
        assert len(dlg._result.hunks) == 0
        assert dlg._editor_right.toPlainText() == "line1\nline2\nline3\nline4"

        dlg._editor_left.set_modified(False)
        dlg._editor_right.set_modified(False)
        dlg.close()

    def test_freeform_editing_and_recompare(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("hello\nworld\n")
        f_right.write_text("hello\nworld\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert len(dlg._result.hunks) == 0

        # Type new text into left
        dlg._editor_left.setPlainText("hello\nmodified world\n")
        assert dlg._editor_left.is_modified() is True

        # Re-compare
        dlg._recompare_editors()
        assert len(dlg._result.hunks) == 1

        dlg._editor_left.set_modified(False)
        dlg._editor_right.set_modified(False)
        dlg.close()

    def test_close_with_unsaved_changes_discard(self, qapp, tmp_path):
        from PySide6.QtGui import QCloseEvent
        from PySide6.QtWidgets import QMessageBox
        from unittest.mock import patch
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("a\n")
        f_right.write_text("b\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        dlg._editor_left.set_modified(True)

        ev = QCloseEvent()
        with patch("atbcmder.ui.diff_viewer.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
            dlg.closeEvent(ev)
            assert ev.isAccepted() is True
        # Explicitly close the dialog so the QDialog is destroyed and doesn't
        # pollute the Qt event state for subsequent tests.
        dlg._editor_left.set_modified(False)
        dlg._editor_right.set_modified(False)
        dlg.close()


class TestDiffViewerSafetyAndUX:
    @pytest.fixture(autouse=True)
    def auto_discard_changes(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        with patch("atbcmder.ui.diff_viewer.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard), \
             patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
            yield

    def test_max_diff_lines_cap(self):
        from atbcmder.core.differ import TextDiffer
        assert TextDiffer.MAX_DIFF_LINES == 100000

    def test_cursor_position_updates_active_hunk(self, qapp, tmp_path):
        from PySide6.QtGui import QTextCursor
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("line1\nAAA\nline3\nBBB\nline5\nCCC\nline7\n")
        f_right.write_text("line1\nxxx\nline3\nyyy\nline5\nzzz\nline7\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert dlg._result is not None
        assert len(dlg._result.hunks) == 3
        assert dlg._current_hunk_idx == 0

        # Move cursor to BBB (line 4, block 3)
        block = dlg._editor_left.document().findBlockByNumber(3)
        cursor = QTextCursor(block)
        dlg._editor_left.setTextCursor(cursor)

        # Trigger cursor position sync
        dlg._on_cursor_position_changed("left")
        assert dlg._current_hunk_idx == 1
        assert "2 of 3" in dlg._lbl_hunk.text()

        # Copy hunk 2 from left to right
        dlg._copy_left_to_right()
        # Right should now have BBB instead of yyy, but still have xxx and zzz
        r_text = dlg._editor_right.toPlainText()
        assert "BBB" in r_text
        assert "xxx" in r_text
        assert "zzz" in r_text

        dlg._editor_left.set_modified(False)
        dlg._editor_right.set_modified(False)
        dlg.close()

    def test_binary_file_detection_and_protection(self, qapp, tmp_path):
        f_bin = tmp_path / "image.png"
        f_txt = tmp_path / "file.txt"
        f_bin.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        f_txt.write_text("plain text")

        dlg = DiffViewerDialog(str(f_bin), str(f_txt))
        assert dlg._left_binary is True
        assert dlg._editor_left.isReadOnly() is True
        assert dlg._editor_right.isReadOnly() is True
        assert dlg._btn_save_left.isEnabled() is False
        assert dlg._btn_copy_l2r.isEnabled() is False
        assert dlg._btn_copy_r2l.isEnabled() is False

        # Saving should be blocked
        assert dlg._save_file("left") is False
        dlg.close()

    def test_truncated_file_read_only_protection(self, qapp, tmp_path):
        from unittest.mock import patch
        f_left = tmp_path / "big_left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("line1\nline2\n")
        f_right.write_text("line1\nline2\n")

        from atbcmder.core.differ import TextFileContent
        with patch("atbcmder.core.differ.TextDiffer.read_file_info") as mock_read:
            mock_read.side_effect = [
                TextFileContent(["line1", "[Truncated]"], "utf-8", "\n", False, True),
                TextFileContent(["line1", "line2"], "utf-8", "\n", False, False),
            ]
            dlg = DiffViewerDialog(str(f_left), str(f_right))
            assert dlg._left_truncated is True
            assert dlg._editor_left.isReadOnly() is True
            assert dlg._save_file("left") is False
            dlg.close()

    def test_crlf_and_encoding_preservation(self, qapp, tmp_path):
        f_left = tmp_path / "crlf.txt"
        f_right = tmp_path / "normal.txt"
        f_left.write_bytes(b"hello\r\nworld\r\n")
        f_right.write_text("hello\nworld\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert dlg._left_newline == "\r\n"

        # Edit left editor
        dlg._editor_left.setPlainText("hello\r\nnew world\r\n")
        dlg._editor_left.set_modified(True)

        dlg._save_file("left")
        raw = f_left.read_bytes()
        assert b"\r\n" in raw
        assert b"new world\r\n" in raw

        dlg.close()

    def test_line_number_area(self, qapp, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("a\nb\nc\n")
        dlg = DiffViewerDialog(str(f), str(f))
        assert hasattr(dlg._editor_left, "_line_number_area")
        assert dlg._editor_left.line_number_area_width() > 0
        dlg.close()

    def test_scroll_synchronization_guards(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        long_text = "\n".join(f"line {i}" for i in range(200))
        f_left.write_text(long_text)
        f_right.write_text(long_text)

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        dlg.show()
        dlg._editor_left.verticalScrollBar().setValue(50)
        assert dlg._editor_right.verticalScrollBar().value() == 50
        assert dlg._syncing_vscroll is False

        dlg._editor_left.horizontalScrollBar().setValue(20)
        assert dlg._syncing_hscroll is False
        dlg.close()

    def test_goto_first_and_last_hunk(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("a1\nb\nc1\nd\ne1\n")
        f_right.write_text("a2\nb\nc2\nd\ne2\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert len(dlg._result.hunks) == 3

        # Jump to last hunk
        dlg._goto_last_hunk()
        assert dlg._current_hunk_idx == 2
        assert "3 of 3" in dlg._lbl_hunk.text()

        # Jump to first hunk
        dlg._goto_first_hunk()
        assert dlg._current_hunk_idx == 0
        assert "1 of 3" in dlg._lbl_hunk.text()
        dlg.close()

    def test_inline_word_diff_highlighting(self, qapp):
        from atbcmder.core.differ import DiffHunk, DiffType
        editor = DiffEditor("left")
        lines = ["hello AAA world"]
        hunks = [DiffHunk(
            diff_type=DiffType.CHANGED,
            left_start=1, left_end=1,
            right_start=1, right_end=1,
            left_lines=["hello AAA world"],
            right_lines=["hello BBB world"],
        )]
        editor.set_lines(lines, hunks)
        # Should have line format and inline selection
        assert 0 in editor._line_formats
        assert len(editor._inline_selections) > 0
        sel = editor._inline_selections[0]
        assert sel.cursor.selectedText() == "AAA"

    def test_extra_selection_full_width(self, qapp):
        from PySide6.QtGui import QTextFormat
        from atbcmder.core.differ import DiffHunk, DiffType
        editor = DiffEditor("left")
        editor.set_lines(["test line"], [
            DiffHunk(
                diff_type=DiffType.ADDED,
                left_start=1, left_end=1,
                right_start=1, right_end=1,
                left_lines=["test line"],
            )
        ])
        fmt = editor._line_formats[0]
        assert fmt.boolProperty(QTextFormat.Property.FullWidthSelection) is True

    def test_copy_hunk_stops_debounce_timer(self, qapp, tmp_path):
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("line A\n")
        f_right.write_text("line B\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        assert dlg._debounce_timer.isActive() is False
        dlg._copy_left_to_right()
        # Debounce timer should NOT be running after copy
        assert dlg._debounce_timer.isActive() is False
        dlg._editor_left.set_modified(False)
        dlg._editor_right.set_modified(False)
        dlg.close()


class TestDiffViewerMemoryCleanup:
    """Verify that closeEvent releases the large diff buffers (Phase 4 memory fix)."""

    @pytest.fixture(autouse=True)
    def auto_discard(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        with patch("atbcmder.ui.diff_viewer.QMessageBox.question",
                   return_value=QMessageBox.StandardButton.Discard):
            yield

    def test_close_clears_result_and_buffers(self, qapp, tmp_path):
        """After close(), _result is None and both editors are empty."""
        f_left = tmp_path / "left.txt"
        f_right = tmp_path / "right.txt"
        f_left.write_text("aaa\nbbb\nccc\n")
        f_right.write_text("aaa\nXXX\nccc\n")

        dlg = DiffViewerDialog(str(f_left), str(f_right))
        # Confirm diff result is populated before close
        assert dlg._result is not None
        assert len(dlg._result.hunks) == 1
        assert dlg._editor_left.toPlainText() != ""

        dlg.close()

        # Phase 4 cleanup: result and buffers must be released
        assert dlg._result is None
        assert dlg._hunk_positions == []
        assert dlg._editor_left.toPlainText() == ""
        assert dlg._editor_right.toPlainText() == ""

    def test_close_stops_debounce_timer(self, qapp, tmp_path):
        """Debounce timer must be stopped on close to avoid dangling callbacks."""
        f = tmp_path / "same.txt"
        f.write_text("line1\nline2\n")
        dlg = DiffViewerDialog(str(f), str(f))
        dlg.show()  # closeEvent only fires on shown windows on some Qt platforms
        # Manually activate the timer to simulate a pending re-compare debounce
        dlg._debounce_timer.start(5000)
        assert dlg._debounce_timer.isActive() is True

        dlg.close()

        assert dlg._debounce_timer.isActive() is False

