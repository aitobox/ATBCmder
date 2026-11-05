"""Tests for QThread lifecycle safety and garbage-collection crash prevention."""

import gc
import sys
import time
from unittest.mock import patch
from PySide6.QtCore import QThread, Signal
from atbcmder.utils.qt_utils import (
    safe_qthread_cleanup,
    is_thread_running,
    reap_orphaned_qthreads,
    _ORPHANED_RUNNING_QTHREADS,
    install_qthread_lifecycle_safety,
)
from atbcmder.core.fs_model import DirectoryLoader, IsDirChecker
from atbcmder.core.transfer_dispatcher import ProcessTransferWorker


class _DummyWorker(QThread):
    def __init__(self, duration: float = 0.2):
        super().__init__()
        self.duration = duration
        self._stopped = False

    def cancel(self):
        self._stopped = True

    def run(self):
        start = time.time()
        while not self._stopped and not self.isInterruptionRequested():
            if time.time() - start >= self.duration:
                break
            time.sleep(0.01)


def test_safe_qthread_cleanup_with_running_thread():
    worker = _DummyWorker(duration=0.5)
    worker.start()
    assert is_thread_running(worker)

    safe_qthread_cleanup(worker, wait_ms=1000)
    assert not is_thread_running(worker)


def test_safe_qthread_cleanup_none_and_invalid():
    # Should not raise on None
    safe_qthread_cleanup(None)

    # Should not raise on finished thread
    worker = _DummyWorker(duration=0.01)
    worker.start()
    worker.wait(1000)
    assert not is_thread_running(worker)
    safe_qthread_cleanup(worker)


def test_qthread_del_prevents_destruction_abort(qtbot):
    """Verify that deleting a running QThread and invoking GC does not abort."""
    install_qthread_lifecycle_safety()

    def run_leaking_thread():
        w = _DummyWorker(duration=0.4)
        w.start()
        # Drop reference without waiting
        del w
        gc.collect()

    run_leaking_thread()
    # If safe_qthread_del failed, the process would have crashed with SIGABRT (code 134).
    # Since we are here, verify that any retained orphan thread winds down.
    qtbot.waitUntil(lambda: len(_ORPHANED_RUNNING_QTHREADS) == 0 or all(not t.isRunning() for t in _ORPHANED_RUNNING_QTHREADS), timeout=3000)
    reap_orphaned_qthreads()


def test_directory_loader_del_safety():
    loader = DirectoryLoader(path="/tmp", show_hidden=False)
    # Testing __del__ directly should not raise
    loader.__del__()


def test_isdir_checker_del_safety():
    checker = IsDirChecker(path="/tmp")
    checker.__del__()


def test_process_transfer_worker_del_safety():
    worker = ProcessTransferWorker(sources=["/tmp/a"], dest_dir="/tmp/b")
    worker.__del__()


def test_finalizing_state_bypasses_qthread_cleanup():
    """Verify that during interpreter finalization, thread cleanups exit immediately without blocking or importing."""
    worker = _DummyWorker(duration=10.0)
    worker.start()

    with patch("sys.is_finalizing", return_value=True):
        # When finalizing, is_thread_running returns False immediately
        assert not is_thread_running(worker)

        # safe_qthread_cleanup must return immediately without waiting or hanging
        t0 = time.time()
        safe_qthread_cleanup(worker, wait_ms=5000)
        assert time.time() - t0 < 0.1

        # Universal __del__ must return immediately without exception or blocking
        t0 = time.time()
        worker.__del__()
        assert time.time() - t0 < 0.1

        # Subclasses __del__ must also return immediately
        loader = DirectoryLoader(path="/tmp", show_hidden=False)
        loader.__del__()

        checker = IsDirChecker(path="/tmp")
        checker.__del__()

        ptw = ProcessTransferWorker(sources=["/tmp/a"], dest_dir="/tmp/b")
        ptw.__del__()

    # Clean up the running dummy thread after test
    worker.cancel()
    worker.wait(1000)

