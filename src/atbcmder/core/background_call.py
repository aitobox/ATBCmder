"""Run a blocking call off the GUI thread with a short synchronous grace period.

Directory scans on local disks finish in microseconds, so popping up a
"Loading…" placeholder for them would only add flicker.  Scans on stalled
network mounts (``/Volumes/...``, NFS, SMB) can block for many seconds.
:class:`BackgroundCall` covers both: it starts the callable on a daemon
thread and waits at most ``grace_ms`` for it.  When the call finishes in time
the result is returned synchronously and no signal is emitted; otherwise the
caller gets ``(False, None)`` immediately and :attr:`BackgroundCall.finished`
delivers the result later on the thread that owns the object (the GUI thread).

A daemon ``threading.Thread`` is used deliberately instead of a shared pool:
a scan that hangs forever on a dead mount must not starve later scans, and
must not keep the interpreter alive at exit.
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)


class BackgroundCall(QObject):
    """One-shot background invocation of ``fn`` with a synchronous grace period.

    ``finished(result)`` is emitted only when the result arrives *after* the
    grace period has expired; exceptions raised by ``fn`` are logged and
    delivered as ``None``.
    """

    finished = Signal(object)

    def __init__(self, fn: Callable[[], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._done = False
        self._gave_up = False
        self._result: Any = None

    def start(self, grace_ms: int = 150) -> tuple[bool, Any]:
        """Start the call; return ``(True, result)`` if it completed within *grace_ms*."""
        thread = threading.Thread(target=self._run, name="atbcmder-bg-call", daemon=True)
        thread.start()
        self._event.wait(max(0, grace_ms) / 1000.0)
        with self._lock:
            if self._done:
                return True, self._result
            self._gave_up = True
        return False, None

    def _run(self) -> None:
        try:
            result = self._fn()
        except Exception:  # noqa: BLE001 - background errors must not kill the thread silently
            logger.exception("Background call failed")
            result = None
        with self._lock:
            self._result = result
            self._done = True
            emit = self._gave_up
        self._event.set()
        if emit:
            try:
                self.finished.emit(result)
            except RuntimeError:
                # Receiver (or this object) was destroyed while we were blocked.
                pass
