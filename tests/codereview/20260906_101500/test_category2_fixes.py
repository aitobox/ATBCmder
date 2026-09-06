import os
import pytest
from unittest.mock import MagicMock
from PySide6.QtCore import QObject, Signal, Qt

from atbcmder.ui.main_window import MainWindow
from atbcmder.core.fs_model import FileSystemModel


class DummyWorker(QObject):
    finished = Signal(bool, str)

    def __init__(self, sources=None, is_move=False):
        super().__init__()
        self.sources = sources or []
        self.is_move = is_move
        self.move = is_move


def test_multi_worker_file_op_in_progress(qtbot):
    """Ensure file_op_in_progress is NOT reset to False while other workers are still running."""
    win = MainWindow()
    qtbot.addWidget(win)

    # Initial state
    for panel in (win.left_panel, win.right_panel):
        for m in panel.all_models():
            assert not m.file_op_in_progress

    w1 = DummyWorker(["/path1"], is_move=False)
    w2 = DummyWorker(["/path2"], is_move=False)

    win._active_workers.add(w1)
    win._active_workers.add(w2)

    for panel in (win.left_panel, win.right_panel):
        for m in panel.all_models():
            m.set_file_op_in_progress(True)

    # Simulate w1 finished
    win.sender = lambda: w1
    win._on_operation_finished(True, "")

    # w2 is still in _active_workers, so file_op_in_progress MUST remain True!
    assert w1 not in win._active_workers
    assert w2 in win._active_workers
    for panel in (win.left_panel, win.right_panel):
        for m in panel.all_models():
            assert m.file_op_in_progress is True

    # Simulate w2 finished
    win.sender = lambda: w2
    win._on_operation_finished(True, "")

    # Now all active workers are done, file_op_in_progress should be False
    assert len(win._active_workers) == 0
    for panel in (win.left_panel, win.right_panel):
        for m in panel.all_models():
            assert m.file_op_in_progress is False

    win.close()


def test_multi_worker_dialog_cleanup(qtbot):
    """Ensure _worker_dialogs closes and cleans up the specific dialog for each worker."""
    win = MainWindow()
    qtbot.addWidget(win)

    w1 = DummyWorker(["/path1"])
    w2 = DummyWorker(["/path2"])

    d1 = MagicMock()
    d2 = MagicMock()

    win._active_workers.add(w1)
    win._active_workers.add(w2)
    win._worker_dialogs[w1] = d1
    win._worker_dialogs[w2] = d2

    # w1 finishes
    win.sender = lambda: w1
    win._on_operation_finished(True, "")

    d1.accept.assert_called_once()
    d1.deleteLater.assert_called_once()
    d2.accept.assert_not_called()
    assert w1 not in win._worker_dialogs
    assert win._worker_dialogs[w2] == d2

    # w2 finishes
    win.sender = lambda: w2
    win._on_operation_finished(True, "")

    d2.accept.assert_called_once()
    d2.deleteLater.assert_called_once()
    assert len(win._worker_dialogs) == 0

    win.close()


def test_multi_tab_refresh_on_completion(qtbot, tmp_path):
    """Ensure all tabs matching modified paths are refreshed across both panels."""
    dir1 = tmp_path / "dir1"
    dir1.mkdir()

    win = MainWindow()
    qtbot.addWidget(win)

    # Add extra tab to left panel pointing to dir1
    win.left_panel.add_tab(str(dir1))
    assert len(win.left_panel.tabs) >= 2

    # Mock refresh on all models
    mock_refreshes = []
    for panel in (win.left_panel, win.right_panel):
        for m in panel.all_models():
            mock = MagicMock()
            m.refresh = mock
            mock_refreshes.append(mock)

    w = DummyWorker([str(dir1 / "file.txt")], is_move=True)
    win._active_workers.add(w)
    win.sender = lambda: w
    win._on_operation_finished(True, "")

    # Every tab model must have received refresh
    for mock in mock_refreshes:
        mock.assert_called()

    win.close()
