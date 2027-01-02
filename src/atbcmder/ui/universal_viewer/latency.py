"""Opt-in latency log for viewer loads.

Set ``ATBCMDER_VIEWER_LATENCY=1`` or ``viewer/latency_log`` in the configuration to log
how long each load spent in ``sniff``, ``mount``, ``parse`` and ``first_paint``
(milliseconds). When it is off, :func:`begin` returns ``None`` and nothing is measured.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QWidget

_log = logging.getLogger(__name__)

ENV_FLAG = "ATBCMDER_VIEWER_LATENCY"
#: How often a watched panel is asked whether it is still loading.
_POLL_MS = 2
STAGES = ("sniff", "mount", "parse", "first_paint")


def enabled() -> bool:
    """True when the user asked for the latency log."""
    flag = os.environ.get(ENV_FLAG)
    if flag is not None:
        return flag.strip().lower() not in ("", "0", "false", "no")
    from atbcmder.core.config import Config
    return bool(Config().get("viewer", "latency_log", default=False))


class LoadTrace(QObject):
    """Times one load; logs a single line once parsing and the first paint are both done."""

    def __init__(self, filepath: str) -> None:
        super().__init__()
        self._name = os.path.basename(filepath)
        self._start = self._last = time.perf_counter()
        self._panel: Optional[QWidget] = None
        self._panel_name = ""
        self.timings: dict[str, float] = {}
        self._poll = QTimer(self)
        self._poll.setInterval(_POLL_MS)
        self._poll.timeout.connect(self._check_loaded)

    def mark(self, stage: str) -> None:
        """Record the time since the previous mark as *stage*."""
        now = time.perf_counter()
        self.timings[stage] = (now - self._last) * 1000.0
        self._last = now

    def watch(self, panel: QWidget) -> None:
        """Measure *panel* from here: its next paint, and the end of its load."""
        self._last = time.perf_counter()
        self._panel = panel
        self._panel_name = type(panel).__name__
        panel.installEventFilter(self)
        self._poll.start()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Paint and "first_paint" not in self.timings:
            self.timings["first_paint"] = (time.perf_counter() - self._last) * 1000.0
            self._finish_if_complete()
        return False

    def _check_loaded(self) -> None:
        if not getattr(self._panel, "is_loading", False):
            self._poll.stop()
            self.timings["parse"] = (time.perf_counter() - self._last) * 1000.0
            self._finish_if_complete()

    def _finish_if_complete(self) -> None:
        if "parse" in self.timings and "first_paint" in self.timings:
            stages = " ".join(f"{s}={self.timings.get(s, 0.0):.1f}ms" for s in STAGES)
            _log.info("viewer latency %s [%s] %s", self._name, self._panel_name, stages)
            self.stop()

    def stop(self) -> None:
        """Detach from the panel."""
        self._poll.stop()
        panel, self._panel = self._panel, None
        if panel is None:
            return
        try:
            panel.removeEventFilter(self)
        except RuntimeError:  # the panel was already deleted
            pass


def begin(filepath: str) -> Optional[LoadTrace]:
    """A trace for loading *filepath*, or ``None`` when the log is off."""
    return LoadTrace(filepath) if enabled() else None
