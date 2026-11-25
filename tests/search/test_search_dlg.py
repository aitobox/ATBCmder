"""Tests for SearchDialog lifecycle and memory cleanup (Phase 4 memory fix)."""
from __future__ import annotations

import sys
import pytest

# Skip only in headless Linux environments without a display or offscreen backend.
# macOS uses the native 'cocoa' Qt platform without DISPLAY/WAYLAND_DISPLAY.
import os

_no_display = (
    sys.platform != "darwin"
    and os.environ.get("DISPLAY") is None
    and os.environ.get("WAYLAND_DISPLAY") is None
    and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
    and not os.environ.get("CI")
)
pytestmark = pytest.mark.skipif(_no_display, reason="No display available")

from PySide6.QtCore import Qt

from atbcmder.ui.search_dlg import SearchDialog


class TestSearchDialogLifecycle:
    """WA_DeleteOnClose and memory cleanup behaviour."""

    def test_wa_delete_on_close_set_by_default(self, qapp, tmp_path):
        """WA_DeleteOnClose must be set in __init__ regardless of call site."""
        dlg = SearchDialog(str(tmp_path))
        assert dlg.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose) is True
        dlg.close()

    def test_close_event_clears_results_list(self, qapp, tmp_path):
        """closeEvent must empty the results QListWidget."""
        from PySide6.QtWidgets import QListWidgetItem

        dlg = SearchDialog(str(tmp_path))
        # Manually populate the results list to simulate a finished search.
        for i in range(5):
            item = QListWidgetItem(f"file_{i}.txt")
            item.setData(Qt.ItemDataRole.UserRole, str(tmp_path / f"file_{i}.txt"))
            dlg.results_list.addItem(item)
        assert dlg.results_list.count() == 5

        dlg.close()

        assert dlg.results_list.count() == 0

    def test_close_event_clears_found_filepaths(self, qapp, tmp_path):
        """closeEvent must empty _found_filepaths to release path strings."""
        dlg = SearchDialog(str(tmp_path))
        dlg._found_filepaths = [str(tmp_path / f"f{i}.txt") for i in range(10)]
        assert len(dlg._found_filepaths) == 10

        dlg.close()

        assert len(dlg._found_filepaths) == 0

    def test_modal_exec_path_also_has_delete_on_close(self, qapp, tmp_path):
        """SearchDialog opened via exec() (modal path) must also have WA_DeleteOnClose.

        Previously only cmd_AddNewSearch() set the attribute; the modal path at
        main_window.py:6246 did not.  Moving setAttribute to __init__ fixes both.
        """
        dlg = SearchDialog(str(tmp_path), parent=None)
        assert dlg.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose) is True
        dlg.close()
