"""Regression tests for issue #163.

* VFS temp download/upload never hangs on the local event loop, honours
  Cancel / Esc, and never blocks the GUI thread waiting on a stalled worker.
* A failed background connect aborts ``_open_vfs_file`` without a download.
* ``Esc`` (``reject()``) cancels the operation of progress/update dialogs.
* ``DirTreeModel.index_from_path`` never scans on the GUI thread and empty
  directories notify the view.
"""
from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QModelIndex, QThread, QTimer, Signal

from atbcmder.core import tree_model as tree_model_mod
from atbcmder.core.tree_model import DirTreeModel
from atbcmder.ui import main_window as mw
from atbcmder.ui.dialogs import FileOpProgressDialog


class _FakeWorker(QThread):
    """Transfer worker whose run() behaviour is controlled by the test."""
    finished_signal = Signal(bool, str)
    progress_signal = Signal(str, int, int)

    def __init__(self, mode: str) -> None:
        super().__init__()
        self.mode = mode
        self.cancelled = False
        self.success = False
        self.error_msg = ""
        self.release = threading.Event()

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:
        if self.mode == "stall":
            self.release.wait(10)  # simulated socket stuck in I/O, ignores cancel
        self.success = not self.cancelled
        self.finished_signal.emit(self.success, "")


def _dialog() -> FileOpProgressDialog:
    return FileOpProgressDialog("t")


def test_transfer_finishing_immediately_does_not_hang(qapp):
    worker = _FakeWorker("instant")
    t0 = time.monotonic()
    assert mw._run_vfs_transfer(worker, _dialog(), None) is True
    assert time.monotonic() - t0 < 3
    assert worker.success and not worker.cancelled


@pytest.mark.parametrize("how", ["cancel_button", "esc"])
def test_cancel_on_stalled_worker_returns_without_waiting(qapp, how):
    worker = _FakeWorker("stall")
    dlg = _dialog()
    trigger = dlg.cancel_btn.click if how == "cancel_button" else dlg.reject
    QTimer.singleShot(100, trigger)
    t0 = time.monotonic()
    finished = mw._run_vfs_transfer(worker, dlg, None)
    elapsed = time.monotonic() - t0
    try:
        assert finished is False
        assert worker.cancelled
        assert elapsed < 3  # GUI thread was not blocked on worker.wait()
    finally:
        worker.release.set()
        worker.wait(3000)


def test_programmatic_close_does_not_cancel(qapp):
    dlg = _dialog()
    spy = MagicMock()
    dlg.cancel_requested.connect(spy)
    dlg.show()
    dlg.close()
    spy.assert_not_called()
    assert not dlg.isVisible()


def test_progress_dialog_esc_cancels_then_hides(qapp):
    dlg = _dialog()
    spy = MagicMock()
    dlg.cancel_requested.connect(spy)
    dlg.show()
    dlg.reject()  # Esc
    spy.assert_called_once()
    assert dlg.isVisible() and not dlg.cancel_btn.isEnabled()
    dlg.reject()  # second Esc hides
    assert not dlg.isVisible()
    spy.assert_called_once()


def test_connect_dialog_close_after_success_is_not_cancel(qapp):
    """Closing the progress dialog after a successful connect must not flag a cancel."""
    driver = MagicMock()
    win = MagicMock()
    win._connect_vfs_in_background = mw.MainWindow._connect_vfs_in_background.__get__(win, mw.MainWindow)
    with patch("atbcmder.ui.main_window.VFSSessionCache") as cache:
        cache.get_session.return_value = None
        cache.get_or_connect.return_value = driver
        got, err, cancelled = win._connect_vfs_in_background("vfs://sftp://u@h/f.txt")
    assert got is driver and not cancelled and err == ""


def test_open_vfs_file_aborts_when_connect_fails(qapp):
    win = MagicMock()
    win._open_vfs_file = mw.MainWindow._open_vfs_file.__get__(win, mw.MainWindow)
    win._connect_vfs_in_background.return_value = (None, "Host unreachable", False)
    with patch("atbcmder.ui.main_window.QMessageBox.critical") as critical, \
         patch("atbcmder.ui.main_window.VFSDownloadWorker") as worker_cls:
        win._open_vfs_file("vfs://sftp://u@h/f.txt")
    win._download_vfs_temp.assert_not_called()
    worker_cls.assert_not_called()
    critical.assert_called_once()
    assert critical.call_args[0][2] == "Host unreachable"


def test_download_temp_returns_none_when_user_cancels_stalled_worker(qapp, tmp_path):
    created: list[_FakeWorker] = []

    def factory(*_a, **_k):
        w = _FakeWorker("stall")
        created.append(w)
        return w

    win = MagicMock()
    win._download_vfs_temp = mw.MainWindow._download_vfs_temp.__get__(win, mw.MainWindow)
    real_init = FileOpProgressDialog.show

    def show_and_cancel(self):
        real_init(self)
        QTimer.singleShot(100, self.reject)

    with patch("atbcmder.ui.main_window.VFSDownloadWorker", side_effect=factory), \
         patch("atbcmder.ui.main_window.VFSSessionCache"), \
         patch("atbcmder.ui.main_window.vfs_temp_dir", return_value=str(tmp_path)), \
         patch.object(FileOpProgressDialog, "show", show_and_cancel), \
         patch("atbcmder.ui.main_window.QMessageBox.critical") as critical:
        t0 = time.monotonic()
        result = win._download_vfs_temp("vfs://sftp://u@h/f.txt")
        elapsed = time.monotonic() - t0
    try:
        assert result is None
        assert elapsed < 3
        critical.assert_not_called()
        assert list(tmp_path.iterdir()) == []  # temp file removed
    finally:
        created[0].release.set()
        created[0].wait(3000)


# ---------------------------------------------------------------------------
# Update dialogs
# ---------------------------------------------------------------------------

def test_download_progress_dialog_esc_cancels_worker(qapp):
    from atbcmder.ui.upgrade_dialog import DownloadProgressDialog

    info = MagicMock(filename="ATBCmder-9.9.9.dmg", download_url="https://x", sha256_url=None)
    dlg = DownloadProgressDialog(info)
    worker = MagicMock()
    dlg.worker = worker
    with patch("atbcmder.ui.upgrade_dialog.delete_thread_when_finished") as retire, \
         patch("atbcmder.ui.upgrade_dialog.QMessageBox.question") as question:
        dlg.reject()  # Esc
        worker.cancel.assert_called_once()
        retire.assert_called_once_with(worker)
        dlg.on_finished("/tmp/late.dmg")  # late signal after cancel is ignored
        question.assert_not_called()
    assert dlg.worker is None


def test_download_progress_dialog_reject_ignored_while_installing(qapp):
    from atbcmder.ui.upgrade_dialog import DownloadProgressDialog

    info = MagicMock(filename="ATBCmder-9.9.9.dmg", download_url="https://x", sha256_url=None)
    dlg = DownloadProgressDialog(info)
    worker = MagicMock()
    dlg.worker = worker
    dlg._installing = True
    dlg.reject()
    worker.cancel.assert_not_called()


def test_check_update_dialog_esc_retires_fetch_thread(qapp):
    from atbcmder.ui.upgrade_dialog import CheckUpdateDialog

    dlg = CheckUpdateDialog()
    worker = MagicMock()
    dlg.worker = worker
    with patch("atbcmder.ui.upgrade_dialog.delete_thread_when_finished") as retire, \
         patch("atbcmder.ui.upgrade_dialog.FetchWorker") as fetch_cls:
        dlg.reject()
        retire.assert_called_once_with(worker)
        dlg.start_check()  # delayed timer firing after close must not start a check
        fetch_cls.assert_not_called()
    dlg.show_error("late")
    assert dlg._status[0] == "checking"


# ---------------------------------------------------------------------------
# DirTreeModel
# ---------------------------------------------------------------------------

def test_index_from_path_never_scans_on_gui_thread(qtbot, tmp_path, monkeypatch):
    (tmp_path / "a" / "b").mkdir(parents=True)
    model = DirTreeModel(str(tmp_path))
    threads: list[bool] = []
    real = tree_model_mod._scan_entries

    def spy(path, show_files):
        threads.append(threading.current_thread() is threading.main_thread())
        return real(path, show_files)

    monkeypatch.setattr(tree_model_mod, "_scan_entries", spy)
    idx = model.index_from_path(str(tmp_path / "a" / "b"))
    assert idx.isValid() and model.data(idx) == "b"
    assert threads and not any(threads)


def test_index_from_path_resumes_after_slow_scan(qtbot, tmp_path, monkeypatch):
    (tmp_path / "a" / "b").mkdir(parents=True)
    model = DirTreeModel(str(tmp_path))
    gate = threading.Event()
    real = tree_model_mod._scan_entries
    monkeypatch.setattr(tree_model_mod, "_FETCH_GRACE_MS", 10)
    monkeypatch.setattr(tree_model_mod, "_scan_entries", lambda p, f: (gate.wait(5), real(p, f))[1])
    target = str(tmp_path / "a" / "b")
    t0 = time.monotonic()
    assert not model.index_from_path(target).isValid()
    assert time.monotonic() - t0 < 1
    with qtbot.waitSignal(model.path_ready, timeout=3000) as blocker:
        gate.set()
    assert blocker.args == [target]
    assert model.index_from_path(target).isValid()


def test_tree_view_syncs_when_path_ready(qtbot, tmp_path, monkeypatch):
    from atbcmder.ui.tree_view import DirTreeView

    (tmp_path / "a" / "b").mkdir(parents=True)
    view = DirTreeView(str(tmp_path))
    qtbot.addWidget(view)
    gate = threading.Event()
    real = tree_model_mod._scan_entries
    monkeypatch.setattr(tree_model_mod, "_FETCH_GRACE_MS", 10)
    monkeypatch.setattr(tree_model_mod, "_scan_entries", lambda p, f: (gate.wait(5), real(p, f))[1])
    view.sync_to_path(str(tmp_path / "a" / "b"))
    assert not view.currentIndex().isValid()
    gate.set()
    qtbot.waitUntil(lambda: view.currentIndex().isValid() and view.tree_model.data(view.currentIndex()) == "b",
                    timeout=3000)


def test_empty_directory_fetch_notifies_view(qtbot, tmp_path):
    (tmp_path / "empty").mkdir()
    model = DirTreeModel(str(tmp_path))
    idx = model.index(0, 0)
    assert model.hasChildren(idx)  # unscanned directory looks expandable
    with qtbot.waitSignal(model.layoutChanged, timeout=1000):
        model.fetchMore(idx)
    assert not model.hasChildren(idx)
    assert not model.canFetchMore(idx)
