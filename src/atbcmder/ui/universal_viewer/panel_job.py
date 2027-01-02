"""Cancellable background work for viewer panels.

A :class:`PanelJobSlot` owns at most one job for a panel. Starting another job, or
calling :meth:`PanelJobSlot.cancel`, drops every result of the previous one, so a slow
load can never overwrite a newer file. Callbacks always run on the GUI thread.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

_log = logging.getLogger(__name__)


#: A job pauses until the window has not asked a model for this long, but not longer than the limit.
_QUIET_SECONDS = 0.003
_MAX_PAUSE_SECONDS = 0.25
_last_model_call = 0.0


def note_model_call() -> None:
    """Called where the GUI thread is busy with many small steps while a job may be running.

    Table models whose rows are read by jobs do so each time a view asks for something, and
    :class:`~.html_filler.HtmlFiller` around every slice.

    Every answer needs the interpreter lock. A busy job gives it up only every few
    milliseconds, and a repaint asks hundreds of times, so jobs wait until it is done.
    """
    global _last_model_call
    _last_model_call = time.monotonic()


def _give_way() -> None:
    now = time.monotonic()
    limit = now + _MAX_PAUSE_SECONDS
    while now - _last_model_call < _QUIET_SECONDS and now < limit:
        time.sleep(0.001)
        now = time.monotonic()


class JobCancelled(Exception):
    """Raised inside a job to stop after a cancellation."""


class JobContext:
    """Handed to the work function: cancellation checks and partial results."""

    def __init__(self, publish: Callable[[object], None]) -> None:
        self._event = threading.Event()
        self._publish = publish

    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        """Raise :class:`JobCancelled` once the job has been superseded; give way to the window."""
        _give_way()
        if self._event.is_set():
            raise JobCancelled

    def check_and_yield(self) -> None:
        """Like :meth:`check`, and let a waiting window have the interpreter lock at once.

        For steps of about a millisecond or more. A repaint can need the lock a hundred
        times, and would otherwise wait some milliseconds for it each time.
        """
        self.check()
        time.sleep(0.0001)

    def publish(self, value: object) -> None:
        """Deliver a partial result to the GUI thread."""
        self.check()
        self._publish(value)

    def cancel(self) -> None:
        self._event.set()


Work = Callable[[JobContext], object]


class _JobSignals(QObject):
    partial = Signal(int, object)
    done = Signal(int, object)
    failed = Signal(int, object)


class _Job(QRunnable):
    def __init__(self, generation: int, work: Work) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _JobSignals()
        self.context = JobContext(lambda value: self.signals.partial.emit(generation, value))
        self._generation = generation
        self._work = work

    def run(self) -> None:
        if self.context.cancelled():
            return
        try:
            self._deliver(self.signals.done, self._work(self.context))
        except JobCancelled:
            return
        except Exception as exc:  # handed to the panel, which must not wait forever
            self._deliver(self.signals.failed, exc)

    def _deliver(self, signal: Any, value: object) -> None:
        if self.context.cancelled():
            return
        try:
            signal.emit(self._generation, value)
        except RuntimeError:  # Qt deleted the signals while the application was closing
            _log.debug("Dropped the result of a viewer job: its receiver is gone")


class DaemonPool:
    """Runs jobs that may wait for a server, in threads that never delay the end of the program.

    Qt waits for the threads of its own pools when the application closes.
    """

    def __init__(self, threads: int) -> None:
        self._free = threading.BoundedSemaphore(threads)

    def start(self, job: QRunnable, _priority: int = 0) -> None:
        threading.Thread(target=self._run, args=(job,), name="viewer-download", daemon=True).start()

    def _run(self, job: QRunnable) -> None:
        with self._free:
            job.run()


class PanelJobSlot(QObject):
    """Runs one job at a time and reports only the newest job's results."""

    def __init__(
        self, parent: Optional[QObject] = None, *, priority: int = 0,
        pool: Optional[DaemonPool] = None,
    ) -> None:
        super().__init__(parent)
        self._pool = pool
        self._generation = 0
        self._priority = priority
        self._job: Optional[_Job] = None
        self._on_done: Optional[Callable[[Any], None]] = None
        self._on_error: Optional[Callable[[Exception], None]] = None
        self._on_partial: Optional[Callable[[Any], None]] = None

    @property
    def is_running(self) -> bool:
        return self._job is not None

    def start(
        self,
        work: Work,
        *,
        on_done: Callable[[Any], None],
        on_error: Optional[Callable[[Exception], None]] = None,
        on_partial: Optional[Callable[[Any], None]] = None,
    ) -> None:
        """Run *work* on the pool (Qt's global one by default), replacing any job still in flight."""
        self.cancel()
        job = _Job(self._generation, work)
        self._job = job
        self._on_done, self._on_error, self._on_partial = on_done, on_error, on_partial
        queued = Qt.ConnectionType.QueuedConnection
        job.signals.partial.connect(self._handle_partial, queued)
        job.signals.done.connect(self._handle_done, queued)
        job.signals.failed.connect(self._handle_failed, queued)
        (self._pool or QThreadPool.globalInstance()).start(job, self._priority)

    def cancel(self) -> None:
        """Drop the current job; its results are ignored from now on."""
        self._generation += 1
        job, self._job = self._job, None
        self._on_done = self._on_error = self._on_partial = None
        if job is not None:
            job.context.cancel()

    def _handle_partial(self, generation: int, value: object) -> None:
        if generation == self._generation and self._on_partial is not None:
            self._on_partial(value)

    def _handle_done(self, generation: int, result: object) -> None:
        if generation != self._generation:
            return
        callback = self._on_done
        self._job = None
        if callback is not None:
            callback(result)

    def _handle_failed(self, generation: int, error: Exception) -> None:
        if generation != self._generation:
            return
        callback = self._on_error
        self._job = None
        if callback is not None:
            callback(error)
        else:
            _log.warning("Viewer background job failed: %s", error)
