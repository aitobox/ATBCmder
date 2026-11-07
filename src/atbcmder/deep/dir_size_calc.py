"""
Background directory-size calculator.

Uses a pool of QThread workers so that calculating occupied space
for many directories never blocks the UI.  Each directory's size
updates independently as its worker finishes.

Workers are cooperatively cancellable, results are tagged with the
directory path and the calculator generation they were started in, and
running workers are anchored in a module-level set so that destroying the
calculator never destroys a QThread whose native thread is still running.
"""
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Signal

from atbcmder.core.file_ops import calc_dir_stats


@dataclass
class DirSizeJob:
    row: int
    path: str


# Strong references to every worker whose native thread has not finished yet.
# Released from the worker's own native ``finished()`` signal.
_LIVE_WORKERS: set["_Worker"] = set()


class _Worker(QThread):
    """Single-directory size calculation worker."""

    # generation, row, path, files, dirs, size (object avoids int32 overflow)
    result = Signal(int, int, str, int, int, object)
    # Emitted last from run(), always after ``result``; carries the worker so
    # the calculator can retire exactly this one (issue #158).
    done = Signal(object)

    def __init__(self, job: DirSizeJob, generation: int) -> None:
        super().__init__()
        self._job = job
        self._generation = generation
        _LIVE_WORKERS.add(self)
        self.finished.connect(self._release)

    def run(self) -> None:
        try:
            try:
                files, dirs, size = calc_dir_stats(
                    self._job.path, cancel_check=self.isInterruptionRequested
                )
            except Exception:
                files, dirs, size = 0, 0, 0  # best-effort
            if not self.isInterruptionRequested():
                self.result.emit(
                    self._generation, self._job.row, self._job.path, files, dirs, size
                )
        finally:
            self.done.emit(self)

    def _release(self) -> None:
        _LIVE_WORKERS.discard(self)
        self.deleteLater()


class DirSizeCalculator(QObject):
    """
    Calculate directory sizes in a background thread pool.

    Usage::

        calc = DirSizeCalculator(max_workers=4)
        calc.add_jobs([DirSizeJob(row=0, path="/a"), DirSizeJob(row=1, path="/b")])

        @calc.dir_completed.connect
        def on_one(row: int, path: str, files: int, dirs: int, size): ...

        @calc.all_completed.connect
        def on_done(): ...

        calc.start()
    """

    dir_completed = Signal(int, str, int, int, object)  # row, path, files, dirs, size
    all_completed = Signal()

    def __init__(self, max_workers: int = 4, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._max = max(1, max_workers)
        self._queue: list[DirSizeJob] = []
        self._cancelled = False
        self._generation = 0
        self._workers: set[_Worker] = set()

    # -- public API ------------------------------------------------------------

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def add_jobs(self, jobs: list[DirSizeJob]) -> None:
        self._queue.extend(jobs)

    def start(self) -> None:
        if self._cancelled:
            self._generation += 1
        self._cancelled = False
        self._schedule()

    def cancel(self) -> None:
        """Drop queued jobs and ask every running worker to stop."""
        self._cancelled = True
        self._generation += 1
        self._queue.clear()
        for worker in list(self._workers):
            worker.requestInterruption()
        self._workers.clear()

    # -- internal --------------------------------------------------------------

    def _schedule(self) -> None:
        while len(self._workers) < self._max and self._queue and not self._cancelled:
            job = self._queue.pop(0)
            worker = _Worker(job, self._generation)
            self._workers.add(worker)
            worker.result.connect(self._on_result)
            # Not ``finished`` + polling thread state: that also dropped
            # workers whose queued ``result`` had not been delivered yet.
            worker.done.connect(self._on_worker_done)
            worker.start()

    def _on_result(self, generation: int, row: int, path: str,
                   files: int, dirs: int, size: int) -> None:
        if self._cancelled or generation != self._generation:
            return
        self.dir_completed.emit(row, path, files, dirs, size)

    def _on_worker_done(self, worker: _Worker) -> None:
        if worker not in self._workers:
            return  # dropped by cancel(); its run must not complete a newer one
        self._workers.discard(worker)
        if self._cancelled:
            return
        self._schedule()
        if not self._workers and not self._queue:
            self.all_completed.emit()
