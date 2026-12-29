"""Non-blocking feedback shown inside the window instead of an information alert (issue #455).

HIG ``Alerts``: "Avoid using an alert merely to provide information." Results
that need no decision go to the nearest in-window status area and are
announced to VoiceOver, so they never need a click:

1. the main window's active panel status line;
2. a window's own ``QStatusBar`` (viewers and editors);
3. a ``status_label`` the dialog already shows;
4. otherwise a short banner along the bottom of the window.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QDialogButtonBox, QLabel, QMainWindow, QStatusBar, QWidget

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_MS = 5000

try:  # Qt 6.8+
    from PySide6.QtGui import QAccessibleAnnouncementEvent
except ImportError:  # pragma: no cover - older Qt without announcements
    QAccessibleAnnouncementEvent = None  # type: ignore[assignment,misc]


def announce(widget: QWidget | None, message: str) -> None:
    """Ask the screen reader (VoiceOver, Orca) to read *message* without moving focus."""
    if widget is None or not message or QAccessibleAnnouncementEvent is None:
        return
    try:
        if QAccessible.isActive():
            QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(widget, message))
    except (RuntimeError, TypeError) as exc:
        logger.debug("Accessibility announcement failed: %s", exc)


class FeedbackBanner(QLabel):
    """A one-line message along the bottom of a window that hides itself."""

    OBJECT_NAME = "InWindowFeedbackBanner"

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setObjectName(self.OBJECT_NAME)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._apply_style()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        window.installEventFilter(self)
        self.hide()

    def _apply_style(self) -> None:
        from ..core.theme_manager import ThemeManager
        t = ThemeManager.instance().tokens()
        self.setStyleSheet(
            f"#{self.OBJECT_NAME} {{ background: {t.surface}; color: {t.text}; border: 1px solid {t.border};"
            f" border-radius: 8px; padding: 6px 12px; }}"
        )

    def show_message(self, message: str, timeout_ms: int) -> None:
        self._apply_style()  # The banner is reused; pick up any appearance change since.
        self.setText(message)
        self.setAccessibleName(message)
        self._reposition()
        self.show()
        self.raise_()
        self._timer.start(max(1000, timeout_ms))

    def _reposition(self) -> None:
        window = self.parentWidget()
        if window is None:
            return
        max_width = max(200, min(window.width() - 24, 560))
        self.setMinimumSize(0, 0)
        self.setMaximumSize(max_width, 16777215)
        self.adjustSize()
        width = max(min(200, max_width), min(self.sizeHint().width(), max_width))
        self.setFixedWidth(width)
        self.adjustSize()
        bottom_limit = window.height() - 12
        for button_box in window.findChildren(QDialogButtonBox):
            if not button_box.isVisible():
                continue
            box_top = button_box.mapTo(window, QPoint(0, 0)).y()
            if box_top + button_box.height() >= window.height() // 2:
                bottom_limit = min(bottom_limit, box_top - 12)
        self.move((window.width() - width) // 2, max(0, bottom_limit - self.height()))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize and self.isVisible():
            self._reposition()
        return super().eventFilter(watched, event)


def _banner_for(window: QWidget) -> FeedbackBanner:
    banner = window.findChild(FeedbackBanner, FeedbackBanner.OBJECT_NAME, Qt.FindChildOption.FindDirectChildrenOnly)
    return banner if banner is not None else FeedbackBanner(window)


def notify_in_window(widget: QWidget | None, message: str, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> str:
    """Show *message* in the nearest in-window status area and announce it.

    Returns where it went ("panel", "statusbar", "label", "banner" or "log"),
    which tests use to check the routing.
    """
    window = widget.window() if widget is not None else None
    # Status lines hold one line; keep multi-line results readable there.
    message = " ".join(part.strip() for part in message.splitlines() if part.strip())
    if window is None:
        logger.info("%s", message)
        return "log"
    target = "banner"
    show_panel = getattr(window, "_show_panel_message", None)
    if callable(show_panel) and getattr(window, "active_panel", None) is not None:
        show_panel(message, timeout_ms)
        target = "panel"
    elif isinstance(window, QMainWindow) and window.findChild(QStatusBar) is not None:
        bar = window.statusBar()
        bar.show()
        bar.showMessage(message, timeout_ms)
        target = "statusbar"
    elif isinstance(getattr(window, "status_label", None), QLabel):
        window.status_label.setText(message)
        target = "label"
    else:
        _banner_for(window).show_message(message, timeout_ms)
    announce(window, message)
    return target
