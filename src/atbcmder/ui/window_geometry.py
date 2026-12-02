"""Persist and restore top-level window geometry in the XML config.

Viewer and editor windows store ``QWidget.saveGeometry()`` (which also records
the maximized state) as base64 under ``<section>.window_geometry``.  A window
closed while fullscreen keeps the previously saved geometry, so the next window
never reopens fullscreen by surprise.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget

_log = logging.getLogger(__name__)

GEOMETRY_KEY = "window_geometry"


def _target_screen_for_window(window: QWidget) -> QScreen | None:
    """Resolve the most relevant QScreen for *window* (or primaryScreen fallback)."""
    g = window.frameGeometry() if window.isVisible() else window.geometry()
    if g.isValid() and g.width() > 0 and g.height() > 0:
        screen = QGuiApplication.screenAt(g.center())
        if screen is not None:
            return screen
        best_screen: QScreen | None = None
        best_area = 0
        for candidate in QGuiApplication.screens():
            inter = candidate.availableGeometry().intersected(g)
            area = max(0, inter.width()) * max(0, inter.height())
            if area > best_area:
                best_area = area
                best_screen = candidate
        if best_screen is not None:
            return best_screen

    parent = window.parentWidget()
    if parent is not None:
        ps = parent.screen()
        if ps is not None:
            return ps
    return window.screen() or QGuiApplication.primaryScreen()


def clamp_window_to_screen(window: QWidget, screen: QScreen | None = None) -> bool:
    """Clamp *window*'s size and position inside *screen*'s ``availableGeometry()``.

    Returns True when the geometry was adjusted. Maximized and fullscreen windows
    are left untouched.
    """
    if window.isFullScreen() or window.isMaximized():
        return False

    target_screen = screen or _target_screen_for_window(window)
    if target_screen is None:
        return False

    avail = target_screen.availableGeometry()
    if not avail.isValid() or avail.width() <= 0 or avail.height() <= 0:
        return False

    g = window.geometry()
    if window.isVisible():
        fg = window.frameGeometry()
        frame_left = max(0, g.left() - fg.left())
        frame_top = max(0, g.top() - fg.top())
        frame_right = max(0, fg.right() - g.right())
        frame_bottom = max(0, fg.bottom() - g.bottom())
    else:
        frame_left = frame_top = frame_right = frame_bottom = 0

    max_client_w = max(1, avail.width() - frame_left - frame_right)
    max_client_h = max(1, avail.height() - frame_top - frame_bottom)

    new_w = min(max(1, g.width()), max_client_w)
    new_h = min(max(1, g.height()), max_client_h)

    min_x = avail.left() + frame_left
    max_x = max(min_x, avail.left() + avail.width() - new_w - frame_right)
    min_y = avail.top() + frame_top
    max_y = max(min_y, avail.top() + avail.height() - new_h - frame_bottom)

    if window.testAttribute(Qt.WidgetAttribute.WA_Moved) or window.isVisible():
        new_x = max(min_x, min(g.x(), max_x))
        new_y = max(min_y, min(g.y(), max_y))
    else:
        new_x = max(min_x, min(avail.left() + (avail.width() - new_w) // 2, max_x))
        new_y = max(min_y, min(avail.top() + (avail.height() - new_h) // 2, max_y))

    if (new_x, new_y, new_w, new_h) == (g.x(), g.y(), g.width(), g.height()):
        return False

    if (new_w, new_h) != (g.width(), g.height()):
        window.resize(new_w, new_h)
    if (new_x, new_y) != (g.x(), g.y()):
        # move() positions the top-left of the window frame, not the client area.
        window.move(new_x - frame_left, new_y - frame_top)
    return True


def restore_window_geometry(window: QWidget, section: str) -> bool:
    """Apply the geometry saved for *section* and clamp it to the active screen."""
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
    restored = bool(window.restoreGeometry(data))
    if restored:
        clamp_window_to_screen(window)
    return restored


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
