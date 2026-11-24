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

from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtCore import QMetaMethod, QObject, QThread, Signal, Qt, QMutex, QMutexLocker

from atbcmder.core.copy_options import CopyOptions, from_config


# Task status constants.
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"


@dataclass
class TransferTask:
    """A single file operation task queued for background execution."""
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

    def __post_init__(self) -> None:
        if not self.description:
            count = len(self.sources)
            self.description = f"{self.title}: {count} item(s) -> {self.dest}"


class TransferQueue(QThread):
    """A single serial transfer queue. Processes tasks in FIFO order."""

    task_started = Signal(object)   # TransferTask
    task_finished = Signal(object, bool, str)  # TransferTask, success, message
    queue_changed = Signal()        # Generic change notification (add/remove/reorder)
    conflict_detected = Signal(object, str, str)  # TransferTask, src, dest
    dir_conflict_detected = Signal(object, str, str)  # TransferTask, src_dir, dest_dir

    def __init__(self, queue_id: int, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._queue_id = queue_id
        self._tasks: deque[TransferTask] = deque()
        self._current: Optional[TransferTask] = None
        self._running = False
        self._mutex = QMutex()

    @property
    def queue_id(self) -> int:
        return self._queue_id

    @property
    def tasks(self) -> list[TransferTask]:
        """Return all tasks (queued + current) as a list for display."""
        with QMutexLocker(self._mutex):
            result: list[TransferTask] = []
            if self._current is not None:
                result.append(self._current)
            result.extend(self._tasks)
            return result

    @property
    def is_busy(self) -> bool:
        with QMutexLocker(self._mutex):
            return self._current is not None

    def enqueue(self, task: TransferTask) -> None:
        """Add a task to the end of the queue."""
        task.status = STATUS_QUEUED
        # C2-2 fix: determine should_start and flip _running atomically so that
        # two concurrent callers cannot both see should_start=True and both call
        # self.start(), which would crash QThread with a double-start error.
        with QMutexLocker(self._mutex):
            self._tasks.append(task)
            if not self._running:
                self._running = True
                should_start = True
            else:
                should_start = False
        self.queue_changed.emit()
        if should_start:
            self.start()

    def cancel_task(self, task: TransferTask) -> None:
        """Cancel a queued or running task."""
        is_current = False
        is_in_queue = False
        worker = None
        with QMutexLocker(self._mutex):
            task.cancel_requested = True
            if self._current is not None and self._current is task:
                is_current = True
                worker = task.worker
            elif task in self._tasks:
                is_in_queue = True
                self._tasks.remove(task)

        if is_current:
            # If the worker does not exist yet, run() sees cancel_requested
            # right after creating it and never starts the transfer.
            if worker is not None:
                worker.cancel()
            task.status = STATUS_CANCELLED
        elif is_in_queue:
            task.status = STATUS_CANCELLED
            self.queue_changed.emit()

    def remove_completed(self) -> None:
        """Remove all completed/failed/cancelled tasks from the queue."""
        with QMutexLocker(self._mutex):
            self._tasks = deque(
                t for t in self._tasks
                if t.status in (STATUS_QUEUED, STATUS_RUNNING)
            )
        self.queue_changed.emit()

    def _has_listener(self, signal_name: str) -> bool:
        """True if someone outside the queue will answer ``signal_name``.

        Inside a TransferQueueManager the queue signal is always relayed to the
        manager's signal of the same name, so the manager's receivers decide.
        """
        owner = self.parent()
        target = owner if isinstance(owner, TransferQueueManager) else self
        return target.isSignalConnected(QMetaMethod.fromSignal(getattr(target, signal_name)))

    def run(self) -> None:
        """Process tasks from the queue sequentially."""
        try:
            while True:
                with QMutexLocker(self._mutex):
                    if not self._tasks:
                        self._current = None
                        self._running = False
                        break
                    task = self._tasks.popleft()
                    if task.status == STATUS_CANCELLED or task.cancel_requested:
                        continue
                    task.status = STATUS_RUNNING
                    self._current = task

                self.task_started.emit(task)
                self.queue_changed.emit()

                # Create the appropriate worker based on whether this is a VFS transfer.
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
                    worker = StreamCopyWorker(
                        task.sources, task.dest,
                        is_move=task.move, options=task.options,
                        **extra_kwargs,
                    )
                elif is_vfs:
                    from atbcmder.vfs.network_transfer import NetworkTransferWorker
                    worker = NetworkTransferWorker(
                        task.sources, task.dest,
                        move=task.move, options=task.options,
                        **extra_kwargs,
                    )
                else:
                    from atbcmder.core.transfer_dispatcher import TransferDispatcher
                    disp_kwargs = {"rename_to": task.rename_to} if task.rename_to else {}
                    worker = TransferDispatcher.create_worker(
                        task.sources, task.dest,
                        move=task.move, options=task.options,
                        **disp_kwargs,
                    )

                with QMutexLocker(self._mutex):
                    task.worker = worker
                    cancelled_early = task.cancel_requested

                if cancelled_early:
                    with QMutexLocker(self._mutex):
                        task.worker = None
                        task.status = STATUS_CANCELLED
                    # Never started: dropping the last reference frees it safely
                    # (deleteLater would need an event loop in this thread).
                    del worker
                    self.task_finished.emit(task, False, "Cancelled")
                    self.queue_changed.emit()
                    continue

                # Capture the worker's finished signal via DirectConnection so the
                # slot runs immediately in the worker's thread when emitted (no
                # event loop needed in this queue thread).
                result = {"success": True, "message": ""}

                def _on_finished(success: bool, message: str, _r: dict[str, object] = result) -> None:
                    _r["success"] = success
                    _r["message"] = message

                worker.finished.connect(_on_finished, Qt.ConnectionType.DirectConnection)

                if hasattr(worker, "conflict_detected"):
                    def _on_conflict(s: str, d: str, w: QObject = worker, t: TransferTask = task) -> None:
                        if self._has_listener("conflict_detected"):
                            self.conflict_detected.emit(t, s, d)
                        else:
                            if hasattr(w, "resolve_conflict"):
                                w.resolve_conflict("skip")

                    worker.conflict_detected.connect(_on_conflict, Qt.ConnectionType.DirectConnection)

                if hasattr(worker, "dir_conflict_detected"):
                    def _on_dir_conflict(s: str, d: str, w: QObject = worker, t: TransferTask = task) -> None:
                        # Forward to the UI; with no listener answer immediately so
                        # a ConflictMode.ASK worker never blocks the queue forever.
                        if self._has_listener("dir_conflict_detected"):
                            self.dir_conflict_detected.emit(t, s, d)
                        elif hasattr(w, "resolve_dir_conflict"):
                            w.resolve_dir_conflict("skip")

                    worker.dir_conflict_detected.connect(_on_dir_conflict, Qt.ConnectionType.DirectConnection)

                try:
                    worker.start()
                    worker.wait()
                finally:
                    with QMutexLocker(self._mutex):
                        task.worker = None

                success = result["success"]
                message = result["message"]

                with QMutexLocker(self._mutex):
                    if not success and task.status != STATUS_CANCELLED:
                        task.status = STATUS_FAILED
                        task.error_msg = message
                    elif success and task.status != STATUS_CANCELLED:
                        task.status = STATUS_COMPLETED

                self.task_finished.emit(task, success, message)
                self.queue_changed.emit()
        finally:
            with QMutexLocker(self._mutex):
                self._current = None
                self._running = False


class TransferQueueManager(QObject):
    """Singleton manager for 3 parallel transfer queues."""

    queues_changed = Signal()
    conflict_detected = Signal(object, str, str)  # TransferTask, src, dest
    dir_conflict_detected = Signal(object, str, str)  # TransferTask, src_dir, dest_dir

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._queues: list[TransferQueue] = []
        for i in range(3):
            q = TransferQueue(i, self)
            q.queue_changed.connect(self.queues_changed)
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
        """Return total number of non-completed tasks across all queues."""
        count = 0
        for q in self._queues:
            for t in q.tasks:
                if t.status in (STATUS_QUEUED, STATUS_RUNNING):
                    count += 1
        return count


# Module-level singleton.
_queue_manager: Optional[TransferQueueManager] = None


def get_queue_manager() -> TransferQueueManager:
    """Return the process-wide TransferQueueManager singleton."""
    global _queue_manager
    if _queue_manager is None:
        _queue_manager = TransferQueueManager()
    return _queue_manager
