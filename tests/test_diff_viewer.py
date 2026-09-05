"""Tests for the diff viewer dialog."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

# Skip if no display available (CI environments).
pytestmark = pytest.mark.skipif(
    os.environ.get("DISPLAY") is None and os.environ.get("WAYLAND_DISPLAY") is None
    and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
    and not os.environ.get("CI"),
    reason="No display available",
)

from PySide6.QtWidgets import QApplication

from atbcmder.ui.diff_viewer import DiffViewerDialog, DiffEditor


class TestDiffViewerDialog:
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
        assert f_right.read_text() == "line1\nmodified line\nline3"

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
        assert f_left.read_text() == "aaa\nXXX\nccc"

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
