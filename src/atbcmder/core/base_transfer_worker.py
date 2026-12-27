"""
Base class for background file transfer workers (local & network VFS).
Encapsulates thread safety, pause/resume mutex handling, progress calculation, and cancellation.
"""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QMutex, QObject, QThread, QWaitCondition, Signal


class BaseTransferWorker(QThread):
    """Abstract base worker thread for long-running transfer operations."""

    # (current_file, bytes_done, bytes_total, files_done, files_total, speed_bps, eta_seconds)
    progress_detailed = Signal(str, float, float, int, int, float, float)
    conflict_detected = Signal(str, str)
    finished = Signal(bool, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._cancelled = False
        self._errors: list[str] = []

        self._files_copied = 0
        self._files_total = 0
        self._total_files = 0  # legacy alias
        self._bytes_copied = 0
        self._bytes_total = 0
        self._total_bytes = 0  # legacy alias
        self._start_time = time.time()
        self._total_paused_time = 0.0

        self._paused = False
        self._pause_mutex = QMutex()
        self._pause_cond = QWaitCondition()

        self._resolution: Optional[str] = None
        self._mutex = QMutex()
        self._wait_cond = QWaitCondition()

    def cancel(self) -> None:
        """Cancel the operation immediately."""
        self._mutex.lock()
        try:
            self._resolution = "cancel"
            self._cancelled = True
            self._wait_cond.wakeAll()
        finally:
            self._mutex.unlock()
        self._pause_mutex.lock()
        try:
            self._pause_cond.wakeAll()
        finally:
            self._pause_mutex.unlock()

    def pause(self) -> None:
        """Pause the ongoing transfer."""
        self._pause_mutex.lock()
        try:
            self._paused = True
        finally:
            self._pause_mutex.unlock()

    def resume(self) -> None:
        """Resume a paused transfer."""
        self._pause_mutex.lock()
        try:
            self._paused = False
            self._pause_cond.wakeAll()
        finally:
            self._pause_mutex.unlock()

    def is_paused(self) -> bool:
        self._pause_mutex.lock()
        try:
            return self._paused
        finally:
            self._pause_mutex.unlock()

    def _check_paused(self) -> None:
        """Helper for worker loop: block if paused until resumed or cancelled."""
        self._pause_mutex.lock()
        try:
            while self._paused and not self._cancelled:
                pause_start = time.time()
                self._pause_cond.wait(self._pause_mutex)
                self._total_paused_time += (time.time() - pause_start)
        finally:
            self._pause_mutex.unlock()

    def wake_for_conflict(self, resolution: Optional[str]) -> None:
        """Unblock UI thread waiting for conflict resolution dialog."""
        self._mutex.lock()
        try:
            self._resolution = resolution
            self._wait_cond.wakeAll()
        finally:
            self._mutex.unlock()

    def _emit_detailed_progress(
        self,
        current_file: str,
        current_bytes: int = 0,
        current_total_bytes: int = 0,
    ) -> None:
        """Calculate speed & remaining time and emit progress_detailed signal."""
        elapsed = time.time() - self._start_time - self._total_paused_time
        if elapsed <= 0.05:
            bytes_sec = 0.0
            est_sec = 0.0
        else:
            bytes_sec = self._bytes_copied / elapsed
            total_remaining = max(0, (self._bytes_total or self._total_bytes) - self._bytes_copied)
            est_sec = total_remaining / bytes_sec if bytes_sec > 0 else 0.0

        self.progress_detailed.emit(
            current_file,
            float(self._bytes_copied),
            float(self._bytes_total or self._total_bytes),
            self._files_copied,
            self._files_total or self._total_files,
            float(bytes_sec),
            float(est_sec),
        )
