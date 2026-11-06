"""Regression tests for issue #123: transfer queue hangs and worker lifecycle."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

import pytest
from PySide6.QtCore import QObject, QThread, Signal

from atbcmder.core import transfer_queue as tq
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.transfer_dispatcher import ProcessTransferWorker, TransferDispatcher
from atbcmder.core.transfer_queue import (
    STATUS_CANCELLED, STATUS_COMPLETED, TransferQueue, TransferTask,
)
from atbcmder.utils.qt_utils import delete_thread_when_finished


def _make_tree(tmp_path):
    src = tmp_path / "src" / "folder"
    src.mkdir(parents=True)
    (src / "new.txt").write_text("new")
    dest = tmp_path / "dest"
    (dest / "folder").mkdir(parents=True)
    (dest / "folder" / "old.txt").write_text("old")
    return src, dest


def _run_queue(qtbot, queue: TransferQueue, task: TransferTask) -> list:
    results: list = []
    queue.task_finished.connect(lambda t, ok, msg: results.append((ok, msg)))
    queue.enqueue(task)
    qtbot.waitUntil(lambda: bool(results) and not queue.isRunning(), timeout=10000)
    return results


def _ask_options() -> CopyOptions:
    return CopyOptions(conflict_dir=ConflictMode.ASK, conflict_file=ConflictMode.ASK)


def test_queued_copy_into_existing_folder_without_listener_completes(qtbot, tmp_path) -> None:
    src, dest = _make_tree(tmp_path)
    queue = TransferQueue(0)
    task = TransferTask(sources=[str(src)], dest=str(dest), options=_ask_options())
    results = _run_queue(qtbot, queue, task)
    assert results and results[0][0] is True
    assert task.status == STATUS_COMPLETED
    # Unattended default for directory conflicts is the non-destructive "skip".
    assert not (dest / "folder" / "new.txt").exists()
    assert (dest / "folder" / "old.txt").read_text() == "old"


def test_queued_dir_conflict_is_forwarded_and_answered(qtbot, tmp_path) -> None:
    src, dest = _make_tree(tmp_path)
    queue = TransferQueue(0)
    seen: list = []

    def _answer(task, s, d) -> None:
        seen.append((s, d))
        task.worker.resolve_dir_conflict("merge")

    from PySide6.QtCore import Qt
    queue.dir_conflict_detected.connect(_answer, Qt.ConnectionType.DirectConnection)
    task = TransferTask(sources=[str(src)], dest=str(dest), options=_ask_options())
    results = _run_queue(qtbot, queue, task)
    assert results[0][0] is True
    assert seen == [(str(src), str(dest / "folder"))]
    assert (dest / "folder" / "new.txt").read_text() == "new"
    assert (dest / "folder" / "old.txt").read_text() == "old"


def test_manager_forwards_dir_conflict_signal() -> None:
    mgr = tq.TransferQueueManager()
    got: list = []
    mgr.dir_conflict_detected.connect(lambda t, s, d: got.append((s, d)))
    mgr.queues[1].dir_conflict_detected.emit(None, "a", "b")
    assert got == [("a", "b")]


def test_cancel_before_worker_creation_is_honored(qtbot, tmp_path, monkeypatch) -> None:
    src = tmp_path / "a.txt"
    src.write_text("data")
    dest = tmp_path / "out"
    dest.mkdir()
    queue = TransferQueue(0)
    task = TransferTask(sources=[str(src)], dest=str(dest), options=CopyOptions())
    real_create = TransferDispatcher.create_worker

    def _create_and_cancel(*args, **kwargs):
        # Cancel lands in the window between `_current = task` and `task.worker = worker`.
        queue.cancel_task(task)
        return real_create(*args, **kwargs)

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_create_and_cancel))
    results = _run_queue(qtbot, queue, task)
    assert results[0][0] is False
    assert task.status == STATUS_CANCELLED
    assert not (dest / "a.txt").exists()


class _SlowFinishWorker(QThread):
    finished = Signal(bool, str)

    def run(self) -> None:
        self.finished.emit(True, "")
        time.sleep(0.3)


def test_delete_thread_when_finished_waits_for_native_finish(qtbot) -> None:
    worker = _SlowFinishWorker()
    destroyed: list = []
    worker.destroyed.connect(lambda: destroyed.append(True))
    emitted: list = []
    worker.finished.connect(lambda ok, msg: emitted.append(ok))
    worker.start()
    qtbot.waitUntil(lambda: bool(emitted), timeout=3000)
    assert worker.isRunning()
    delete_thread_when_finished(worker)
    qtbot.wait(50)
    assert not destroyed  # still running → not deleted yet
    qtbot.waitUntil(lambda: bool(destroyed), timeout=3000)


def test_delete_thread_when_finished_on_stopped_thread(qtbot) -> None:
    worker = QThread()
    destroyed: list = []
    worker.destroyed.connect(lambda: destroyed.append(True))
    delete_thread_when_finished(worker)
    qtbot.waitUntil(lambda: bool(destroyed), timeout=3000)
    delete_thread_when_finished(None)  # no-op


class _DualSignalWorker(QObject):
    finished = Signal(bool, str)
    operation_completed = Signal(bool, str)


class _FinishedOnlyWorker(QObject):
    finished = Signal(bool, str)


def test_completion_slot_connected_once_for_dual_signal_worker() -> None:
    from atbcmder.ui.main_window import _connect_worker_completion
    calls: list = []
    worker = _DualSignalWorker()
    _connect_worker_completion(worker, lambda ok, msg: calls.append(msg))
    # StreamCopyWorker emits both signals for one failure.
    worker.operation_completed.emit(False, "boom")
    worker.finished.emit(False, "boom")
    assert calls == ["boom"]

    calls.clear()
    other = _FinishedOnlyWorker()
    _connect_worker_completion(other, lambda ok, msg: calls.append(msg))
    other.finished.emit(True, "ok")
    assert calls == ["ok"]


def test_process_worker_drains_stderr_concurrently(qtbot) -> None:
    script = (
        "import sys\n"
        "sys.stdin.readline()\n"
        "sys.stderr.write('E' * 300000 + 'TAIL')\n"
        "sys.stderr.flush()\n"
    )
    worker = ProcessTransferWorker(["/nonexistent"], "/tmp")
    worker.process = subprocess.Popen(
        [sys.executable, "-c", script],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8",
    )
    results: list = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)),
                            type=__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.ConnectionType.DirectConnection)
    t = threading.Thread(target=worker._run_transfer, daemon=True)
    t.start()
    t.join(timeout=15)
    try:
        assert not t.is_alive(), "stdout reader deadlocked on a full stderr pipe"
        assert results and results[0][0] is False
        assert results[0][1].endswith("TAIL")
    finally:
        worker._cleanup_process()


def test_queue_inside_manager_without_ui_listener_does_not_hang(qtbot, tmp_path) -> None:
    src, dest = _make_tree(tmp_path)
    mgr = tq.TransferQueueManager()  # relays queue signals, but nobody listens
    queue = mgr.queues[0]
    task = TransferTask(sources=[str(src)], dest=str(dest), options=_ask_options())
    results = _run_queue(qtbot, queue, task)
    assert results[0][0] is True
    assert task.status == STATUS_COMPLETED


def test_delete_thread_when_finished_survives_dropped_python_reference(qtbot) -> None:
    import gc
    worker = _SlowFinishWorker()
    destroyed: list = []
    worker.destroyed.connect(lambda: destroyed.append(True))
    worker.start()
    delete_thread_when_finished(worker)
    del worker
    gc.collect()  # must not destroy the still-running QThread
    qtbot.waitUntil(lambda: bool(destroyed), timeout=3000)
