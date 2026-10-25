"""
Tests for preserving focus row and scroll position after deleting files and refreshing.
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QCoreApplication
from PySide6.QtWidgets import QApplication

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.ui.file_panel import FilePanel


def test_file_panel_delete_preserves_focus_and_scroll(qtbot, tmp_path):
    """Test that deleting a file in the middle of a long file list preserves focus and scrollbar position."""
    sub = tmp_path / "long_list"
    sub.mkdir()
    # Create 60 files
    for i in range(60):
        (sub / f"file_{i:03d}.txt").write_text(f"content {i}")

    panel = FilePanel(str(sub))
    qtbot.addWidget(panel)
    panel.resize(600, 300)
    panel.show()
    QApplication.processEvents()

    model = panel.current_model()
    view = panel.current_view()
    qtbot.waitUntil(lambda: len(model.entries) >= 61, timeout=5000)  # ".." + 60 files

    # Focus on item 30 (file_029.txt)
    target_row = 30
    target_name = model.entries[target_row].name
    assert target_name == "file_029.txt"

    # Set selection & scroll to target
    view.setCurrentIndex(model.index(target_row, 0))
    model.set_active_row(target_row)
    view.scrollTo(model.index(target_row, 0))
    QApplication.processEvents()

    vscroll_before = view.verticalScrollBar().value()
    assert vscroll_before > 0, "Vertical scrollbar should be scrolled down into the list"

    # Now delete file_029.txt from disk
    (sub / target_name).unlink()

    # Trigger model refresh (as done by _on_operation_finished)
    model.refresh()
    qtbot.waitUntil(lambda: len(model.entries) == 60, timeout=5000)
    QApplication.processEvents()

    # The active row must NOT jump to 0!
    assert model._active_row == target_row
    assert model.entries[model._active_row].name == "file_030.txt"

    # Table view's current index must also stay at target_row
    assert view.currentIndex().row() == target_row

    # Vertical scrollbar must NOT have reset to 0 (top of the panel)
    vscroll_after = view.verticalScrollBar().value()
    assert vscroll_after > 0
    # Scroll position should remain close to where it was
    assert abs(vscroll_after - vscroll_before) <= 50

    panel.close()
