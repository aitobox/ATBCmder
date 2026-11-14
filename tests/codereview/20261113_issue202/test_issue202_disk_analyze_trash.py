"""Regression tests for issue #202: Disk Analyze trash runs on a DeleteWorker, not the GUI thread."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from atbcmder.ui.system_tools import disk_analyze_panel as dap


def _wait_for_worker(panel: dap.DiskAnalyzePanel, timeout_s: float = 5.0) -> None:
    import time

    deadline = time.monotonic() + timeout_s
    while panel._trash_worker is not None and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    assert panel._trash_worker is None, "trash worker did not finish"


@pytest.fixture
def panel(qapp, tmp_path: Path):
    p = dap.DiskAnalyzePanel(str(tmp_path))
    yield p
    p.close()


def test_move_to_trash_runs_off_gui_thread_and_refreshes(panel, tmp_path: Path) -> None:
    target = tmp_path / "big_dir"
    target.mkdir()
    calls: list[threading.Thread] = []

    def fake_trash(path: str) -> None:
        calls.append(threading.current_thread())

    with patch.object(panel, "get_selected_path", return_value=str(target)), \
         patch.object(dap.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
         patch("atbcmder.platform.macos.send_to_trash", side_effect=fake_trash), \
         patch.object(panel, "start_analyze") as start_analyze, \
         patch.object(dap.QMessageBox, "warning") as warning:
        panel._on_move_to_trash()
        assert panel._trash_worker is not None
        _wait_for_worker(panel)

    assert len(calls) == 1
    assert calls[0] is not threading.main_thread()
    warning.assert_not_called()
    start_analyze.assert_called_once_with(panel.target_path)
    assert "big_dir" in panel.status_label.text()


def test_move_to_trash_error_is_shown(panel, tmp_path: Path) -> None:
    target = tmp_path / "f.txt"
    target.write_text("x")

    with patch.object(panel, "get_selected_path", return_value=str(target)), \
         patch.object(dap.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
         patch("atbcmder.platform.macos.send_to_trash", side_effect=RuntimeError("disk on fire")), \
         patch.object(panel, "start_analyze") as start_analyze, \
         patch.object(dap.QMessageBox, "warning") as warning:
        panel._on_move_to_trash()
        _wait_for_worker(panel)

    warning.assert_called_once()
    assert "disk on fire" in warning.call_args.args[2]
    start_analyze.assert_called_once()
    assert target.exists()


def test_move_to_trash_declined_starts_nothing(panel, tmp_path: Path) -> None:
    target = tmp_path / "f.txt"
    target.write_text("x")
    with patch.object(panel, "get_selected_path", return_value=str(target)), \
         patch.object(dap.QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
        panel._on_move_to_trash()
    assert panel._trash_worker is None
    assert target.exists()
