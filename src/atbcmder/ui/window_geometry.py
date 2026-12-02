"""Persist and restore top-level window geometry in the XML config.

Viewer and editor windows store ``QWidget.saveGeometry()`` (which also records
the maximized state) as base64 under ``<section>.window_geometry``.  A window
closed while fullscreen keeps the previously saved geometry, so the next window
never reopens fullscreen by surprise.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray
from PySide6.QtWidgets import QWidget

_log = logging.getLogger(__name__)

GEOMETRY_KEY = "window_geometry"


def restore_window_geometry(window: QWidget, section: str) -> bool:
    """Apply the geometry saved for *section*; return True if one was applied."""
    from atbcmder.core.config import Config
    try:
        encoded = Config().get(section, GEOMETRY_KEY, default="")
    except Exception as exc:  # Config unavailable: keep the default size.
        _log.debug("Window geometry lookup failed for %s: %s", section, exc)
        return False
    if not isinstance(encoded, str) or not encoded:
        return False
    data = QByteArray.fromBase64(encoded.encode("ascii", errors="ignore"))
    if data.isEmpty():
        return False
    return bool(window.restoreGeometry(data))


def save_window_geometry(window: QWidget, section: str) -> None:
    """Store *window*'s geometry and maximized state for *section*."""
    if window.isFullScreen() or window.isMinimized():
        return
    from atbcmder.core.config import Config
    encoded = bytes(window.saveGeometry().toBase64().data()).decode("ascii")
    try:
        Config().set(section, GEOMETRY_KEY, encoded)
    except Exception as exc:  # Never block closing a window on config errors.
        _log.debug("Window geometry save failed for %s: %s", section, exc)
