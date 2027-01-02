"""Wait for viewer panels, which read and parse files on worker threads."""
from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QCoreApplication, QEventLoop


def wait_loaded(host: Any, timeout_ms: int = 15_000) -> Any:
    """Run the event loop until *host* has loaded its file, then return *host*.

    *host* is a viewer panel, a Quick View container or a viewer dialog.
    """
    deadline = time.monotonic() + timeout_ms / 1000
    while _is_loading(host):
        if time.monotonic() > deadline:
            raise AssertionError(f"{type(host).__name__} is still loading after {timeout_ms} ms")
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        time.sleep(0.001)
    return host


def _is_loading(host: Any) -> bool:
    current = getattr(host, "_current_panel", None)
    target = current() if callable(current) else host
    return bool(getattr(target, "is_loading", False))
