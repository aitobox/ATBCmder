"""
Background directory-size calculator.

Uses a pool of QThread workers so that calculating occupied space
for many directories never blocks the UI.  Each directory's size
updates independently as its worker finishes.
"""
from dataclasses import dataclass
from PySide6.QtCore import QObject, QThread, Signal, QMutex
from atbcmder.core.file_ops import calc_dir_stats


@dataclass
class DirSizeJob:
    row: int
    path: str


class _Worker(QThread):
    """Single-directory size calculation worker."""

    result = Signal(int, int, int, object)  # row, files, dirs, size (object avoids int32 overflow)

    def __init__(self, job: DirSizeJob) -> None:
        super().__init__()
        self._job = job

    def run(self) -> None:
        try:
            files, dirs, size = calc_dir_stats(self._job.path)
        except Exception:
            files, dirs, size = 0, 0, 0  # best-effort
        self.result.emit(self._job.row, files, dirs, size)


class DirSizeCalculator(QObject):
    """
    Calculate directory sizes in a background thread pool.

    Usage::

        calc = DirSizeCalculator(max_workers=4)
        calc.add_jobs([DirSizeJob(row=0, path="/a"), DirSizeJob(row=1, path="/b")])

        @calc.dir_completed.connect
        def on_one(row:int, files:int, dirs:int, size): ...

        @calc.all_completed.connect
        def on_done(): ...

        calc.start()
    """

    dir_completed = Signal(int, int, int, object)  # row, files, dirs, size
    all_completed = Signal()

    def __init__(self, max_workers: int = 4, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._max = max(1, max_workers)
        self._queue: list[DirSizeJob] = []
        self._active = 0
        self._cancelled = False
        self._workers: set[_Worker] = set()
        self._mutex = QMutex()

    # -- public API ------------------------------------------------------------

    def add_jobs(self, jobs: list[DirSizeJob]) -> None:
        self._queue.extend(jobs)

    def start(self) -> None:
        self._cancelled = False
        self._schedule()

    def cancel(self) -> None:
        self._mutex.lock()
        self._cancelled = True
        self._queue.clear()
        self._mutex.unlock()

    # -- internal --------------------------------------------------------------

    def _cleanup_worker(self, worker: _Worker) -> None:
        self._mutex.lock()
        try:
            self._workers.discard(worker)
        finally:
            self._mutex.unlock()
        worker.deleteLater()

    def _schedule(self) -> None:
        self._mutex.lock()
        try:
            while self._active < self._max and self._queue and not self._cancelled:
                job = self._queue.pop(0)
                worker = _Worker(job)
                self._workers.add(worker)
                worker.result.connect(self._on_result)
                worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
                worker.finished.connect(self._on_finished)
                worker.start()
                self._active += 1
        finally:
            self._mutex.unlock()

    def _on_result(self, row: int, files: int, dirs: int, size: int) -> None:
        if not self._cancelled:
            self.dir_completed.emit(row, files, dirs, size)

    def _on_finished(self) -> None:
        self._mutex.lock()
        self._active = max(0, self._active - 1)
        done = self._active == 0 and not self._queue
        self._mutex.unlock()

        if not self._cancelled:
            self._schedule()

        if done and not self._cancelled:
            self.all_completed.emit()