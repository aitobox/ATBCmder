"""Cancellable background reads for the SQLite viewer.

A :class:`ReadOnlyJob` runs on the global thread pool with its own sandboxed connection.
A :class:`JobSlot` owns at most one job for a widget and drops results of replaced jobs.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from typing import Any, Optional

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from .sqlite_readonly import open_read_only

_log = logging.getLogger(__name__)

#: SQLite VM steps between cancellation checks inside one long statement.
_PROGRESS_STEPS = 20_000


class JobCancelled(Exception):
    """Raised inside :meth:`ReadOnlyJob.work` to stop after a cancellation."""


class _JobSignals(QObject):
    result = Signal(int, object)
    failed = Signal(int, str)
    finished = Signal(int)


class ReadOnlyJob(QRunnable):
    """Override :meth:`work`; call :meth:`publish` for each (partial) result."""

    def __init__(self, filepath: str) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _JobSignals()
        self.generation = 0
        self._filepath = filepath
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                self._conn.interrupt()

    def check_cancelled(self) -> None:
        if self._cancelled:
            raise JobCancelled

    def publish(self, result: object) -> None:
        self.check_cancelled()
        self.signals.result.emit(self.generation, result)

    def work(self, conn: sqlite3.Connection) -> None:
        raise NotImplementedError

    def run(self) -> None:
        conn: Optional[sqlite3.Connection] = None
        try:
            with self._lock:
                if self._cancelled:
                    return
                conn = self._conn = open_read_only(self._filepath).connection
            # interrupt() only stops a running statement; this also stops one about to start.
            conn.set_progress_handler(lambda: int(self._cancelled), _PROGRESS_STEPS)
            self.work(conn)
            if not self._cancelled:
                self.signals.finished.emit(self.generation)
        except JobCancelled:
            pass
        except Exception as exc:  # reported to the widget, which must not wait forever
            if not self._cancelled:
                _log.debug("SQLite background read failed: %s", exc)
                self.signals.failed.emit(self.generation, str(exc))
        finally:
            with self._lock:
                self._conn = None
            if conn is not None:
                conn.close()


class JobSlot(QObject):
    """Runs one job at a time; starting another cancels the previous one."""

    result = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._generation = 0
        self._job: Optional[ReadOnlyJob] = None

    @property
    def is_running(self) -> bool:
        return self._job is not None

    @property
    def job(self) -> Optional[ReadOnlyJob]:
        return self._job

    def start(self, job: ReadOnlyJob) -> None:
        self.cancel()
        job.generation = self._generation
        self._job = job
        queued = Qt.ConnectionType.QueuedConnection
        job.signals.result.connect(self._on_result, queued)
        job.signals.failed.connect(self._on_failed, queued)
        job.signals.finished.connect(self._on_finished, queued)
        QThreadPool.globalInstance().start(job)

    def cancel(self) -> None:
        self._generation += 1
        job = self._job
        self._job = None
        if job is not None:
            job.cancel()

    def _on_result(self, generation: int, result: Any) -> None:
        if generation == self._generation:
            self.result.emit(result)

    def _on_failed(self, generation: int, message: str) -> None:
        if generation == self._generation:
            self._job = None
            self.failed.emit(message)

    def _on_finished(self, generation: int) -> None:
        if generation == self._generation:
            self._job = None
            self.finished.emit()
