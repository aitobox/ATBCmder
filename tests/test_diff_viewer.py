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


@pytest.fixture(scope="module")
def qapp():
    """Ensure QApplication exists for the test module."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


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
