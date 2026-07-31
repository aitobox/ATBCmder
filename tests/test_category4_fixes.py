"""
Tests for Category 4 Code Architecture & Refactoring:
- Unified VFS exceptions hierarchy
- BaseTransferWorker common thread safety and progress tracking
- UI action builder helper (create_action)
"""

from PySide6.QtWidgets import QWidget

from atbcmder.vfs.exceptions import (
    VFSError,
    VFSConnectionError,
    VFSFileNotFoundError,
    VFSPermissionError,
    VFSOperationError,
)
from atbcmder.core.base_transfer_worker import BaseTransferWorker
from atbcmder.ui.main_window_actions import create_action


def test_vfs_exceptions_hierarchy():
    """Verify unified VFSError subclasses inherit cleanly and format error strings."""
    err1 = VFSConnectionError("Connection timeout", path="sftp://user@host:22/tmp")
    assert isinstance(err1, VFSError)
    assert "Connection timeout (sftp://user@host:22/tmp)" in str(err1)

    err2 = VFSFileNotFoundError("File not found")
    assert isinstance(err2, VFSError)
    assert str(err2) == "File not found"


def test_base_transfer_worker_pause_resume_cancel():
    """Verify BaseTransferWorker handles pause, resume, and cancel states safely."""
    worker = BaseTransferWorker()
    assert not worker.is_paused()
    assert not worker._cancelled

    worker.pause()
    assert worker.is_paused()

    worker.resume()
    assert not worker.is_paused()

    worker.cancel()
    assert worker._cancelled


def test_create_action_helper(qtbot):
    """Verify create_action creates QAction and binds handler to CommandRegistry."""
    widget = QWidget()
    qtbot.add_widget(widget)

    called = []
    def dummy_cb():
        called.append(True)

    action = create_action(widget, "Test Action", "cm_TestHelpedCmd", dummy_cb, shortcut="Ctrl+H")
    assert action.text() == "Test Action"
    assert action.shortcut().toString() == "Ctrl+H"

    action.trigger()
    assert called == [True]
