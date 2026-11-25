"""TransferQueue engine: history, cancellation, progress, pause/resume, reordering, shutdown."""
from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest
from PySide6.QtCore import QThread, Qt, Signal

from atbcmder.core import transfer_dispatcher as td
from atbcmder.core import transfer_queue as tq
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.core.transfer_dispatcher import ProcessTransferWorker, TransferDispatcher
from atbcmder.core.transfer_queue import (
    STATUS_CANCELLED, STATUS_COMPLETED, STATUS_FAILED, STATUS_PAUSED, STATUS_QUEUED, STATUS_RUNNING,
    TransferQueue, TransferQueueManager, TransferTask,
)

DIRECT = Qt.ConnectionType.DirectConnection


class _FakeWorker(QThread):
    """In-process worker double whose run() blocks until released or cancelled."""

    finished = Signal(bool, str)
    progress_detailed = Signal(str, float, float, int, int, float, float)
    conflict_detected = Signal(str, str)

    def __init__(self, sources, dest, move=False, options=None, **kw) -> None:
        super().__init__()
        self.sources = sources
        self.release = threading.Event()
        self.cancelled = threading.Event()
        self.began = threading.Event()
        self.calls: list[str] = []
        self.progress_burst = 1

    def run(self) -> None:
        self.began.set()
        for i in range(self.progress_burst):
            self.progress_detailed.emit("f.txt", float(i + 1), 100.0, 0, 2, 10.0, 5.0)
        while not self.release.is_set() and not self.cancelled.is_set():
            time.sleep(0.005)
        if self.cancelled.is_set():
            self.finished.emit(False, "Cancelled")
        else:
            self.finished.emit(True, "")

    def cancel(self) -> None:
        self.calls.append("cancel")
        self.cancelled.set()

    def pause(self) -> None:
        self.calls.append("pause")

    def resume(self) -> None:
        self.calls.append("resume")


class _Workers(dict):
    """Created fake workers by first source; ``auto`` names start already released."""

    def __init__(self) -> None:
        super().__init__()
        self.auto: set[str] = set()


@pytest.fixture
def workers(monkeypatch):
    """Route local tasks to _FakeWorker; returns {source: worker} as they are created."""
    created = _Workers()
    auto_release = created.auto

    def _create(sources, dest, move=False, options=None, **kw):
        w = _FakeWorker(sources, dest, move, options, **kw)
        if sources[0] in auto_release:
            w.release.set()
        created[sources[0]] = w
        return w

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_create))
    return created


def _task(name: str) -> TransferTask:
    return TransferTask(sources=[name], dest="/dest", options=CopyOptions())


def _wait_worker(qtbot, workers, name: str) -> _FakeWorker:
    qtbot.waitUntil(lambda: name in workers and workers[name].began.is_set(), timeout=5000)
    return workers[name]


def _wait_idle(qtbot, queue: TransferQueue) -> None:
    qtbot.waitUntil(lambda: not queue.has_active_tasks() and not queue.isRunning(), timeout=5000)


def test_task_ids_are_unique_and_tasks_compare_by_identity() -> None:
    a, b = _task("x"), _task("x")
    assert a.task_id != b.task_id
    assert a != b
    assert a == a
    assert a.status == STATUS_QUEUED and a.percent == 0.0


def test_percent_uses_bytes_then_files() -> None:
    t = _task("x")
    t.bytes_total, t.bytes_done = 200.0, 50.0
    assert t.percent == 25.0
    t.bytes_total = 0.0
    t.files_total, t.files_done = 4, 3
    assert t.percent == 75.0


def test_fifo_execution_and_history_retention(qtbot, workers) -> None:
    workers.auto.update({"a", "b", "c"})
    queue = TransferQueue(0)
    started: list[str] = []
    queue.task_started.connect(lambda t: started.append(t.sources[0]), DIRECT)
    tasks = [_task(n) for n in ("a", "b", "c")]
    for t in tasks:
        queue.enqueue(t)
    _wait_idle(qtbot, queue)
    assert started == ["a", "b", "c"]
    assert [t.status for t in tasks] == [STATUS_COMPLETED] * 3
    # Finished tasks stay visible instead of vanishing.
    assert queue.history == tasks
    assert queue.tasks == tasks
    assert queue.pending_tasks == []


def test_remove_completed_clears_history_and_notifies(qtbot, workers) -> None:
    workers.auto.add("a")
    queue = TransferQueue(0)
    queue.enqueue(_task("a"))
    _wait_idle(qtbot, queue)
    changes: list[int] = []
    queue.queue_changed.connect(lambda: changes.append(1))
    queue.remove_completed()
    assert queue.tasks == []
    assert changes


def test_history_is_capped(qtbot, workers, monkeypatch) -> None:
    queue = TransferQueue(0)
    for i in range(tq.HISTORY_LIMIT + 5):
        queue._history.append(_task(str(i)))
    assert len(queue.history) == tq.HISTORY_LIMIT
    assert queue.history[0].sources == ["5"]


def test_cancel_queued_task(qtbot, workers) -> None:
    queue = TransferQueue(0)
    first, second = _task("a"), _task("b")
    queue.enqueue(first)
    queue.enqueue(second)
    w = _wait_worker(qtbot, workers, "a")
    changes: list[int] = []
    queue.queue_changed.connect(lambda: changes.append(1), DIRECT)
    assert queue.cancel_task(second) is True
    assert second.status == STATUS_CANCELLED
    assert changes
    assert second in queue.history and second not in queue.pending_tasks
    w.release.set()
    _wait_idle(qtbot, queue)
    assert "b" not in workers
    assert first.status == STATUS_COMPLETED
    assert queue.cancel_task(second) is False  # already finished


def test_cancel_running_task_stops_worker_and_continues(qtbot, workers) -> None:
    workers.auto.add("b")
    queue = TransferQueue(0)
    results: list[tuple[str, bool, str]] = []
    queue.task_finished.connect(lambda t, ok, msg: results.append((t.sources[0], ok, msg)), DIRECT)
    first, second = _task("a"), _task("b")
    queue.enqueue(first)
    queue.enqueue(second)
    w = _wait_worker(qtbot, workers, "a")
    changes: list[int] = []
    queue.queue_changed.connect(lambda: changes.append(1), DIRECT)
    assert queue.cancel_task(first) is True
    assert changes, "cancelling the running task must notify the UI"
    assert first.status == STATUS_CANCELLED
    _wait_idle(qtbot, queue)
    assert "cancel" in w.calls
    assert results[0] == ("a", False, "Cancelled")
    assert second.status == STATUS_COMPLETED
    assert first.status == STATUS_CANCELLED


def test_cancel_conflict_blocked_copy_worker(qtbot, tmp_path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("new")
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "a.txt").write_text("old")
    queue = TransferQueue(0)
    asked = threading.Event()
    # A listener that never answers: the worker blocks waiting for a resolution.
    queue.conflict_detected.connect(lambda t, s, d: asked.set(), DIRECT)
    task = TransferTask(sources=[str(src)], dest=str(dest),
                        options=CopyOptions(conflict_file=ConflictMode.ASK))
    queue.enqueue(task)
    qtbot.waitUntil(asked.is_set, timeout=5000)
    assert queue.cancel_task(task) is True
    _wait_idle(qtbot, queue)
    assert task.status == STATUS_CANCELLED
    assert (dest / "a.txt").read_text() == "old"


def test_progress_is_forwarded_and_throttled(qtbot, workers, monkeypatch) -> None:
    monkeypatch.setattr(tq, "PROGRESS_INTERVAL", 10.0)
    queue = TransferQueue(0)
    seen: list[float] = []
    queue.task_progress.connect(lambda t: seen.append(t.bytes_done), DIRECT)
    task = _task("a")

    real_create = TransferDispatcher.create_worker

    def _burst(*a, **kw):
        w = real_create(*a, **kw)
        w.progress_burst = 50
        return w

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_burst))
    queue.enqueue(task)
    w = _wait_worker(qtbot, workers, "a")
    qtbot.waitUntil(lambda: task.bytes_done == 50.0, timeout=5000)
    assert task.current_file == "f.txt"
    assert task.bytes_total == 100.0 and task.files_total == 2
    assert task.speed_bps == 10.0 and task.eta_seconds == 5.0
    assert len(seen) == 1, "progress must be throttled"
    w.release.set()
    _wait_idle(qtbot, queue)
    assert len(seen) == 2  # final emission on completion
    assert task.percent == 100.0 and task.bytes_done == 100.0


def test_manager_relays_task_progress() -> None:
    mgr = TransferQueueManager()
    got: list = []
    mgr.task_progress.connect(got.append)
    t = _task("a")
    mgr.queues[2].task_progress.emit(t)
    assert got == [t]


def test_pause_and_resume_queued_task(qtbot, workers) -> None:
    workers.auto.add("b")
    queue = TransferQueue(0)
    first, second = _task("a"), _task("b")
    queue.enqueue(first)
    queue.enqueue(second)
    w = _wait_worker(qtbot, workers, "a")
    assert queue.pause_task(second) is True
    assert second.status == STATUS_PAUSED
    assert queue.pause_task(second) is False
    w.release.set()
    qtbot.waitUntil(lambda: not queue.isRunning(), timeout=5000)
    assert "b" not in workers, "a paused task must not start"
    assert queue.has_active_tasks()
    assert queue.resume_task(second) is True
    assert second.status in (STATUS_QUEUED, STATUS_RUNNING, STATUS_COMPLETED)
    _wait_idle(qtbot, queue)
    assert second.status == STATUS_COMPLETED


def test_pause_and_resume_running_task_forwards_to_worker(qtbot, workers) -> None:
    queue = TransferQueue(0)
    task = _task("a")
    queue.enqueue(task)
    w = _wait_worker(qtbot, workers, "a")
    assert queue.pause_task(task) is True
    assert task.status == STATUS_PAUSED and w.calls == ["pause"]
    assert queue.resume_task(task) is True
    assert task.status == STATUS_RUNNING and w.calls == ["pause", "resume"]
    w.release.set()
    _wait_idle(qtbot, queue)
    assert task.status == STATUS_COMPLETED


def test_pause_before_worker_start_holds_until_resumed(qtbot, workers, monkeypatch) -> None:
    queue = TransferQueue(0)
    task = _task("a")
    real_create = TransferDispatcher.create_worker

    def _pause_then_create(*a, **kw):
        # Pause lands between dequeue and worker start.
        queue.pause_task(task)
        w = real_create(*a, **kw)
        w.release.set()
        return w

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_pause_then_create))
    queue.enqueue(task)
    qtbot.waitUntil(lambda: "a" in workers, timeout=5000)
    time.sleep(0.2)
    assert not workers["a"].began.is_set()
    assert task.status == STATUS_PAUSED
    queue.resume_task(task)
    _wait_idle(qtbot, queue)
    assert task.status == STATUS_COMPLETED


def test_cancel_while_held_paused_before_start(qtbot, workers, monkeypatch) -> None:
    queue = TransferQueue(0)
    task = _task("a")
    real_create = TransferDispatcher.create_worker

    def _pause_then_create(*a, **kw):
        queue.pause_task(task)
        return real_create(*a, **kw)

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_pause_then_create))
    queue.enqueue(task)
    qtbot.waitUntil(lambda: "a" in workers, timeout=5000)
    queue.cancel_task(task)
    _wait_idle(qtbot, queue)
    assert task.status == STATUS_CANCELLED
    assert not workers["a"].began.is_set()


def test_move_task_up_and_down(qtbot, workers) -> None:
    queue = TransferQueue(0)
    head, b, c = _task("a"), _task("b"), _task("c")
    for t in (head, b, c):
        queue.enqueue(t)
    w = _wait_worker(qtbot, workers, "a")
    assert queue.pending_tasks == [b, c]
    assert queue.move_task_up(c) is True
    assert queue.pending_tasks == [c, b]
    assert queue.move_task_up(c) is False  # already first
    assert queue.move_task_down(b) is False  # already last
    assert queue.move_task_down(c) is True
    assert queue.pending_tasks == [b, c]
    assert queue.move_task_up(head) is False  # running, not pending
    queue.move_task_up(c)
    started: list[str] = []
    queue.task_started.connect(lambda t: started.append(t.sources[0]), DIRECT)
    workers.auto.update({"b", "c"})
    w.release.set()
    _wait_idle(qtbot, queue)
    assert started == ["c", "b"]


def test_manager_shutdown_apis(qtbot, workers) -> None:
    mgr = TransferQueueManager()
    t1, t2, t3 = _task("a"), _task("b"), _task("c")
    mgr.enqueue(t1, 0)
    mgr.enqueue(t2, 0)
    mgr.enqueue(t3, 1)
    _wait_worker(qtbot, workers, "a")
    _wait_worker(qtbot, workers, "c")
    assert mgr.has_active_tasks()
    assert mgr.total_pending() == 3
    found = mgr.find_task(t2.task_id)
    assert found is not None and found[1] is t2 and found[0] is mgr.queues[0]
    assert mgr.find_task(-1) is None
    assert mgr.cancel_all() == 3
    assert mgr.wait_all(5000) is True
    assert not mgr.has_active_tasks()
    assert {t.status for t in (t1, t2, t3)} == {STATUS_CANCELLED}
    assert mgr.total_pending() == 0


def test_worker_creation_error_fails_task_and_queue_continues(qtbot, workers, monkeypatch) -> None:
    workers.auto.add("b")
    real_create = TransferDispatcher.create_worker

    def _maybe_raise(sources, *a, **kw):
        if sources[0] == "a":
            raise ValueError("bad rename target")
        return real_create(sources, *a, **kw)

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_maybe_raise))
    queue = TransferQueue(0)
    bad, good = _task("a"), _task("b")
    queue.enqueue(bad)
    queue.enqueue(good)
    _wait_idle(qtbot, queue)
    assert bad.status == STATUS_FAILED and bad.error_msg == "bad rename target"
    assert good.status == STATUS_COMPLETED
    assert queue.history == [bad, good]


def test_enqueue_right_after_queue_drains_always_runs(qtbot, workers) -> None:
    queue = TransferQueue(0)
    for i in range(15):
        name = f"t{i}"
        workers.auto.add(name)
        task = _task(name)
        queue.enqueue(task)
        qtbot.waitUntil(lambda t=task: t.status == STATUS_COMPLETED, timeout=5000)
    _wait_idle(qtbot, queue)


def test_process_worker_cancel_terminates_unresponsive_child(qtbot, monkeypatch) -> None:
    monkeypatch.setattr(td, "CANCEL_GRACE_SECONDS", 0.3)
    # A child that reads "start" and then hangs without reading further commands.
    script = "import sys, time\nsys.stdin.readline()\ntime.sleep(60)\n"
    worker = ProcessTransferWorker(["/nonexistent"], "/tmp")
    worker.process = subprocess.Popen(
        [sys.executable, "-c", script],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8",
    )
    results: list = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)), DIRECT)
    t = threading.Thread(target=worker._run_transfer, daemon=True)
    t.start()
    try:
        qtbot.waitUntil(lambda: worker._start_sent, timeout=5000)
        started = time.monotonic()
        worker.cancel()
        t.join(timeout=10)
        assert not t.is_alive(), "cancel must not leave the reader blocked"
        assert time.monotonic() - started < 5
        assert results == [(False, "Cancelled")]
    finally:
        worker._cleanup_process()


def test_process_worker_pause_before_start_is_sent_after_start() -> None:
    worker = ProcessTransferWorker(["/nonexistent"], "/tmp")
    sent: list[dict] = []
    worker._write_command_locked = lambda payload: sent.append(payload)  # type: ignore[method-assign]
    worker.pause()
    assert sent == []  # no child yet: remembered only
    assert worker._paused is True
    worker.resume()
    assert worker._paused is False


def test_copy_worker_pause_before_start_is_honoured(qtbot, tmp_path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("data")
    dest = tmp_path / "out"
    dest.mkdir()
    worker = CopyMoveWorker([str(src)], str(dest), options=CopyOptions())
    done = threading.Event()
    worker.finished.connect(lambda ok, msg: done.set(), DIRECT)
    worker.pause()
    worker.start()
    time.sleep(0.3)
    try:
        assert not (dest / "a.txt").exists()
    finally:
        worker.resume()
        assert worker.wait(5000)
    assert done.is_set()
    assert (dest / "a.txt").read_text() == "data"
