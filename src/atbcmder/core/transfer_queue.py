"""
Background transfer queue system.

Provides 3 parallel transfer queues (Queue #1/#2/#3) matching the TC/Double
Commander model. Each queue serializes tasks within itself; queues run in
parallel across each other — essential for multi-physical-disk concurrency.

Tasks are session-persistent (not across app restarts). Each queue is a QThread
that processes a FIFO deque of TransferTask objects. The TransferQueueManager
is a process-wide singleton accessible via get_queue_manager().
"""
from __future__ import annotations

import itertools
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import (
    QMetaMethod, QMutex, QMutexLocker, QObject, QThread, QWaitCondition, Qt, Signal,
)

from atbcmder.core.copy_options import CopyOptions, from_config

logger = logging.getLogger(__name__)


# Task status constants.
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

FINISHED_STATUSES = frozenset({STATUS_COMPLETED, STATUS_FAILED, STATUS_CANCELLED})
ACTIVE_STATUSES = frozenset({STATUS_QUEUED, STATUS_RUNNING, STATUS_PAUSED})

# Finished tasks kept per queue for display; the oldest are dropped beyond this.
HISTORY_LIMIT = 200
# Minimum seconds between two task_progress emissions for the same task.
PROGRESS_INTERVAL = 0.2

_task_ids = itertools.count(1)


@dataclass(eq=False)
class TransferTask:
    """A single file operation task queued for background execution.

    Compared by identity: two tasks with equal fields are still different jobs.
    """
    sources: list[str]
    dest: str
    move: bool = False
    options: CopyOptions = field(default_factory=from_config)
    title: str = "Copy"
    status: str = STATUS_QUEUED
    error_msg: str = ""
    worker: Optional[QThread] = None
    # Set by cancel_task(); honoured even when the cancel lands before the
    # worker exists (between dequeue and worker creation).
    cancel_requested: bool = False
    # Source description for display in the queue viewer.
    description: str = ""
    rename_to: str = ""
    dest_may_be_file: bool = False
    # Stable, process-wide unique id (UI selection must not rely on id()).
    task_id: int = field(default_factory=lambda: next(_task_ids))
    # Set by pause_task(); a running task keeps STATUS_PAUSED until resumed.
    paused: bool = False
    # Live progress, updated from the worker thread under the queue mutex.
    current_file: str = ""
    bytes_done: float = 0.0
    bytes_total: float = 0.0
    files_done: int = 0
    files_total: int = 0
    speed_bps: float = 0.0
    eta_seconds: float = 0.0
    _last_progress_emit: float = field(default=0.0, repr=False)

    def __post_init__(self) -> None:
        if not self.description:
            count = len(self.sources)
            self.description = f"{self.title}: {count} item(s) -> {self.dest}"

    @property
    def percent(self) -> float:
        """Overall progress 0-100, by bytes when known, else by file count."""
        if self.status == STATUS_COMPLETED:
            return 100.0
        if self.bytes_total > 0:
            return max(0.0, min(100.0, self.bytes_done * 100.0 / self.bytes_total))
        if self.files_total > 0:
            return max(0.0, min(100.0, self.files_done * 100.0 / self.files_total))
        return 0.0

    @property
    def is_finished(self) -> bool:
        return self.status in FINISHED_STATUSES


class TransferQueue(QThread):
    """A single serial transfer queue. Processes tasks in FIFO order."""

    task_started = Signal(object)   # TransferTask
    task_finished = Signal(object, bool, str)  # TransferTask, success, message
    task_progress = Signal(object)  # TransferTask (throttled live progress)
    queue_changed = Signal()        # Generic change notification (add/remove/reorder)
    conflict_detected = Signal(object, str, str)  # TransferTask, src, dest
    dir_conflict_detected = Signal(object, str, str)  # TransferTask, src_dir, dest_dir

    def __init__(self, queue_id: int, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._queue_id = queue_id
        self._tasks: deque[TransferTask] = deque()
        self._history: deque[TransferTask] = deque(maxlen=HISTORY_LIMIT)
        self._current: Optional[TransferTask] = None
        self._running = False
        self._mutex = QMutex()
        # Holds a dequeued task whose worker has not started while it is paused.
        self._pause_cond = QWaitCondition()

    @property
    def queue_id(self) -> int:
        return self._queue_id

    @property
    def tasks(self) -> list[TransferTask]:
        """All tasks for display: running, then pending (FIFO), then finished history."""
        with QMutexLocker(self._mutex):
            result: list[TransferTask] = []
            if self._current is not None:
                result.append(self._current)
            result.extend(self._tasks)
            result.extend(self._history)
            return result

    @property
    def pending_tasks(self) -> list[TransferTask]:
        """Tasks waiting to run (queued or paused), in execution order."""
        with QMutexLocker(self._mutex):
            return list(self._tasks)

    @property
    def history(self) -> list[TransferTask]:
        """Finished (completed/failed/cancelled) tasks, oldest first."""
        with QMutexLocker(self._mutex):
            return list(self._history)

    @property
    def current_task(self) -> Optional[TransferTask]:
        with QMutexLocker(self._mutex):
            return self._current

    @property
    def is_busy(self) -> bool:
        with QMutexLocker(self._mutex):
            return self._current is not None

    def has_active_tasks(self) -> bool:
        """True while a task is running or any task is still waiting (even paused)."""
        with QMutexLocker(self._mutex):
            return self._current is not None or bool(self._tasks)

    def active_count(self) -> int:
        """Number of unfinished tasks (running, queued or paused) in this queue."""
        return sum(1 for t in self.tasks if t.status in ACTIVE_STATUSES)

    def find_task(self, task_id: int) -> Optional[TransferTask]:
        for task in self.tasks:
            if task.task_id == task_id:
                return task
        return None

    def enqueue(self, task: TransferTask) -> None:
        """Add a task to the end of the queue."""
        with QMutexLocker(self._mutex):
            task.status = STATUS_PAUSED if task.paused else STATUS_QUEUED
            self._tasks.append(task)
        self.queue_changed.emit()
        self._ensure_started()

    def _ensure_started(self) -> None:
        """Start the queue thread if runnable work is waiting and it is not running.

        ``_running`` is flipped under the mutex so concurrent callers cannot both
        start the thread. A thread that just left its loop may still be finishing;
        ``start()`` on it would be a silent no-op and strand the task, so wait first.
        """
        with QMutexLocker(self._mutex):
            if self._running or not any(not t.paused for t in self._tasks):
                return
            self._running = True
        if self.isRunning() and QThread.currentThread() is not self:
            self.wait()
        self.start()

    def _add_history_locked(self, task: TransferTask) -> None:
        self._history.append(task)

    def cancel_task(self, task: TransferTask) -> bool:
        """Cancel a queued, paused or running task. Returns False if it is not active here."""
        worker = None
        with QMutexLocker(self._mutex):
            if self._current is task:
                task.cancel_requested = True
                task.status = STATUS_CANCELLED
                worker = task.worker
                # Release run() if it is holding the task before starting the worker.
                self._pause_cond.wakeAll()
            elif task in self._tasks:
                self._tasks.remove(task)
                task.cancel_requested = True
                task.status = STATUS_CANCELLED
                self._add_history_locked(task)
            else:
                return False
        # If the worker does not exist yet, run() sees cancel_requested right
        # after creating it and never starts the transfer. Every worker's cancel()
        # also wakes its conflict and pause waits.
        if worker is not None and hasattr(worker, "cancel"):
            worker.cancel()
        self.queue_changed.emit()
        return True

    def cancel_all(self) -> int:
        """Cancel the running task and every pending task. Returns how many were cancelled."""
        with QMutexLocker(self._mutex):
            targets = ([self._current] if self._current is not None else []) + list(self._tasks)
        return sum(1 for task in targets if self.cancel_task(task))

    def pause_task(self, task: TransferTask) -> bool:
        """Pause a pending or running task. A paused pending task is skipped until resumed."""
        worker = None
        with QMutexLocker(self._mutex):
            if task is not self._current and task not in self._tasks:
                return False
            if task.cancel_requested or task.paused:
                return False
            task.paused = True
            task.status = STATUS_PAUSED
            if task is self._current:
                worker = task.worker
        if worker is not None and hasattr(worker, "pause"):
            worker.pause()
        self.queue_changed.emit()
        return True

    def resume_task(self, task: TransferTask) -> bool:
        """Resume a task paused with pause_task()."""
        worker = None
        with QMutexLocker(self._mutex):
            if task is not self._current and task not in self._tasks:
                return False
            if not task.paused:
                return False
            task.paused = False
            if task is self._current:
                task.status = STATUS_RUNNING
                worker = task.worker
                self._pause_cond.wakeAll()
            else:
                task.status = STATUS_QUEUED
        if worker is not None and hasattr(worker, "resume"):
            worker.resume()
        self.queue_changed.emit()
        self._ensure_started()
        return True

    def _move_task(self, task: TransferTask, delta: int) -> bool:
        with QMutexLocker(self._mutex):
            if task not in self._tasks:
                return False
            index = self._tasks.index(task)
            target = index + delta
            if target < 0 or target >= len(self._tasks):
                return False
            del self._tasks[index]
            self._tasks.insert(target, task)
        self.queue_changed.emit()
        return True

    def move_task_up(self, task: TransferTask) -> bool:
        """Run a pending task one slot earlier. False if it is first or not pending."""
        return self._move_task(task, -1)

    def move_task_down(self, task: TransferTask) -> bool:
        """Run a pending task one slot later. False if it is last or not pending."""
        return self._move_task(task, 1)

    def remove_completed(self) -> None:
        """Drop all completed/failed/cancelled tasks from the history."""
        with QMutexLocker(self._mutex):
            self._history.clear()
        self.queue_changed.emit()

    def _has_listener(self, signal_name: str) -> bool:
        """True if someone outside the queue will answer ``signal_name``.

        Inside a TransferQueueManager the queue signal is always relayed to the
        manager's signal of the same name, so the manager's receivers decide.
        """
        owner = self.parent()
        target = owner if isinstance(owner, TransferQueueManager) else self
        return target.isSignalConnected(QMetaMethod.fromSignal(getattr(target, signal_name)))

    def _take_next_locked(self) -> Optional[TransferTask]:
        """Pop the first pending task that is not paused (call with the mutex held)."""
        for task in self._tasks:
            if not task.paused and not task.cancel_requested:
                self._tasks.remove(task)
                return task
        return None

    def _create_worker(self, task: TransferTask) -> QObject:
        """Create the worker that fits the task's source/destination kinds."""
        all_paths = list(task.sources) + [task.dest]
        is_vfs = any(s.startswith("vfs://") for s in all_paths)
        has_archive = any(s.startswith("vfs://") and "://" not in s[6:] for s in all_paths)
        extra_kwargs: dict[str, object] = {
            k: v
            for k, v in (
                ("rename_to", task.rename_to),
                ("dest_may_be_file", task.dest_may_be_file),
            )
            if v
        }

        if has_archive:
            from atbcmder.core.stream_copy_worker import StreamCopyWorker
            return StreamCopyWorker(
                task.sources, task.dest,
                is_move=task.move, options=task.options,
                **extra_kwargs,
            )
        if is_vfs:
            from atbcmder.vfs.network_transfer import NetworkTransferWorker
            return NetworkTransferWorker(
                task.sources, task.dest,
                move=task.move, options=task.options,
                **extra_kwargs,
            )
        from atbcmder.core.transfer_dispatcher import TransferDispatcher
        disp_kwargs = {"rename_to": task.rename_to} if task.rename_to else {}
        return TransferDispatcher.create_worker(
            task.sources, task.dest,
            move=task.move, options=task.options,
            **disp_kwargs,
        )

    def _finish_task(self, task: TransferTask, success: bool, message: str) -> None:
        """Record the outcome, move the task to history and notify listeners."""
        with QMutexLocker(self._mutex):
            task.worker = None
            if task.cancel_requested:
                task.status = STATUS_CANCELLED
                success = False
                message = message or "Cancelled"
            elif success:
                task.status = STATUS_COMPLETED
                if task.bytes_total > 0:
                    task.bytes_done = task.bytes_total
                if task.files_total > 0:
                    task.files_done = task.files_total
                task.eta_seconds = 0.0
            else:
                task.status = STATUS_FAILED
                task.error_msg = message
            task.paused = False
            if self._current is task:
                self._current = None
            self._add_history_locked(task)
        self.task_progress.emit(task)
        self.task_finished.emit(task, success, message)
        self.queue_changed.emit()

    def _connect_worker(self, worker: QObject, task: TransferTask, result: dict[str, object]) -> None:
        """Wire worker signals with DirectConnection: this thread runs no event loop."""
        direct = Qt.ConnectionType.DirectConnection

        def _on_finished(success: bool, message: str, _r: dict[str, object] = result) -> None:
            _r["success"] = success
            _r["message"] = message

        worker.finished.connect(_on_finished, direct)

        if hasattr(worker, "conflict_detected"):
            def _on_conflict(s: str, d: str, w: QObject = worker, t: TransferTask = task) -> None:
                if self._has_listener("conflict_detected"):
                    self.conflict_detected.emit(t, s, d)
                elif hasattr(w, "resolve_conflict"):
                    w.resolve_conflict("skip")

            worker.conflict_detected.connect(_on_conflict, direct)

        if hasattr(worker, "dir_conflict_detected"):
            def _on_dir_conflict(s: str, d: str, w: QObject = worker, t: TransferTask = task) -> None:
                # Forward to the UI; with no listener answer immediately so
                # a ConflictMode.ASK worker never blocks the queue forever.
                if self._has_listener("dir_conflict_detected"):
                    self.dir_conflict_detected.emit(t, s, d)
                elif hasattr(w, "resolve_dir_conflict"):
                    w.resolve_dir_conflict("skip")

            worker.dir_conflict_detected.connect(_on_dir_conflict, direct)

        if hasattr(worker, "progress_detailed"):
            def _on_progress(
                name: str, done: float, total: float, files_done: int, files_total: int,
                speed: float, eta: float, t: TransferTask = task,
            ) -> None:
                now = time.monotonic()
                with QMutexLocker(self._mutex):
                    t.current_file = name
                    t.bytes_done = float(done)
                    t.bytes_total = float(total)
                    t.files_done = int(files_done)
                    t.files_total = int(files_total)
                    t.speed_bps = float(speed)
                    t.eta_seconds = float(eta)
                    if now - t._last_progress_emit < PROGRESS_INTERVAL:
                        return
                    t._last_progress_emit = now
                self.task_progress.emit(t)

            worker.progress_detailed.connect(_on_progress, direct)

    def run(self) -> None:
        """Process tasks from the queue sequentially."""
        clean_exit = False
        try:
            while True:
                with QMutexLocker(self._mutex):
                    task = self._take_next_locked()
                    if task is None:
                        self._current = None
                        self._running = False
                        clean_exit = True
                        break
                    task.status = STATUS_RUNNING
                    self._current = task

                self.task_started.emit(task)
                self.queue_changed.emit()

                try:
                    worker = self._create_worker(task)
                except Exception as exc:  # one bad task must not kill the queue
                    logger.warning("Could not create transfer worker for %s: %s", task.description, exc)
                    self._finish_task(task, False, str(exc) or type(exc).__name__)
                    continue

                with QMutexLocker(self._mutex):
                    task.worker = worker
                    # Paused before its worker started: hold here until resumed or cancelled.
                    while task.paused and not task.cancel_requested:
                        self._pause_cond.wait(self._mutex)
                    cancelled_early = task.cancel_requested

                if cancelled_early:
                    # Never started: dropping the last reference frees it safely
                    # (deleteLater would need an event loop in this thread).
                    del worker
                    self._finish_task(task, False, "Cancelled")
                    continue

                result: dict[str, object] = {"success": True, "message": ""}
                self._connect_worker(worker, task, result)

                try:
                    worker.start()
                    worker.wait()
                finally:
                    with QMutexLocker(self._mutex):
                        task.worker = None

                self._finish_task(task, bool(result["success"]), str(result["message"]))
        finally:
            if not clean_exit:
                with QMutexLocker(self._mutex):
                    self._current = None
                    self._running = False


class TransferQueueManager(QObject):
    """Singleton manager for 3 parallel transfer queues."""

    queues_changed = Signal()
    task_progress = Signal(object)  # TransferTask
    conflict_detected = Signal(object, str, str)  # TransferTask, src, dest
    dir_conflict_detected = Signal(object, str, str)  # TransferTask, src_dir, dest_dir

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._queues: list[TransferQueue] = []
        for i in range(3):
            q = TransferQueue(i, self)
            q.queue_changed.connect(self.queues_changed)
            q.task_progress.connect(self.task_progress)
            q.conflict_detected.connect(self.conflict_detected)
            q.dir_conflict_detected.connect(self.dir_conflict_detected)
            self._queues.append(q)

    @property
    def queues(self) -> list[TransferQueue]:
        return self._queues

    def get_queue(self, index: int) -> TransferQueue:
        """Return the queue at the given 0-based index (0=Queue #1, 1=#2, 2=#3)."""
        return self._queues[index]

    def enqueue(self, task: TransferTask, queue_index: int = 0) -> None:
        """Add a task to the specified queue (0-based index)."""
        if queue_index < 0 or queue_index >= len(self._queues):
            queue_index = 0
        self._queues[queue_index].enqueue(task)

    def total_pending(self) -> int:
        """Return total number of unfinished (queued, running or paused) tasks."""
        return sum(q.active_count() for q in self._queues)

    def find_task(self, task_id: int) -> Optional[tuple[TransferQueue, TransferTask]]:
        """Return (queue, task) for a task id, or None if no queue knows it."""
        for q in self._queues:
            task = q.find_task(task_id)
            if task is not None:
                return q, task
        return None

    def has_active_tasks(self) -> bool:
        """True while any queue has a running or waiting task (used before quitting)."""
        return any(q.has_active_tasks() for q in self._queues)

    def cancel_all(self) -> int:
        """Cancel every running and pending task in all queues. Returns the count."""
        return sum(q.cancel_all() for q in self._queues)

    def wait_all(self, timeout_ms: int = 5000) -> bool:
        """Wait for all queue threads to stop. True if they all stopped in time."""
        deadline = time.monotonic() + max(0, timeout_ms) / 1000.0
        for q in self._queues:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if q.isRunning() and not q.wait(remaining_ms):
                return False
        return True


# Module-level singleton.
_queue_manager: Optional[TransferQueueManager] = None


def get_queue_manager() -> TransferQueueManager:
    """Return the process-wide TransferQueueManager singleton."""
    global _queue_manager
    if _queue_manager is None:
        _queue_manager = TransferQueueManager()
    return _queue_manager
