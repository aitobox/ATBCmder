"""Drag-to-grant permission panel — Qt shell that drives the native Cocoa panel.

On macOS the actual visible floating window is a pure Cocoa NSWindow
(see platform/macos_native_drag_panel.py).  Using a Qt widget as the drag
source is not viable because Qt consumes the underlying NSEvents before they
reach Python, preventing NSDraggingSession from starting correctly.

This class is a QObject (not a QWidget) that:
  1. Opens System Settings to the Full Disk Access pane.
  2. Calls show_native_panel() to display the Cocoa floating window.
  3. Polls has_full_disk_access() every second after a drag is initiated.
  4. Emits signals so the caller can react to grant / dismiss events.

Signals
-------
drag_completed  — drag session started (Cocoa session was created).
granted         — FDA polling confirmed the permission is now active.
dismissed       — user closed the panel without granting.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal

from ..platform.macos_drag_grant import get_app_bundle_path, is_drag_grant_available

logger = logging.getLogger(__name__)


class DragToGrantPanel(QObject):
    """Qt manager for the native Cocoa drag-to-grant floating panel."""

    drag_completed = Signal()
    granted = Signal()
    dismissed = Signal()

    _POLL_INTERVAL_MS = 1000
    _POLL_MAX = 60

    def __init__(
        self,
        permission_name: str = "Full Disk Access",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._permission_name = permission_name
        self._poll_count = 0
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self._POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_fda)
        self._showing = False

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    @staticmethod
    def is_supported() -> bool:
        """True if the native Cocoa drag panel can be shown on this machine."""
        return is_drag_grant_available()

    def show(self) -> None:  # type: ignore[override]
        """Show the native floating panel (no-op if already visible)."""
        if self._showing:
            self._re_raise()
            return

        bundle = get_app_bundle_path()
        if bundle is None:
            return

        from ..platform.macos_native_drag_panel import show_native_panel
        ok = show_native_panel(
            str(bundle),
            on_drag_started=self._on_drag_started,
            on_dismissed=self._on_dismissed,
        )
        self._showing = ok

    def hide(self) -> None:
        """Hide (and release) the native panel."""
        self._showing = False
        self._poll_timer.stop()
        try:
            from ..platform.macos_native_drag_panel import hide_native_panel
            hide_native_panel()
        except Exception as exc:  # Panel may already be gone; hiding is best-effort.
            logger.debug("Failed to hide native drag panel: %s", exc)

    def close(self) -> None:
        self.hide()

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _re_raise(self) -> None:
        try:
            from ..platform.macos_native_drag_panel import show_native_panel
            from ..platform.macos_drag_grant import get_app_bundle_path
            b = get_app_bundle_path()
            if b:
                show_native_panel(
                    str(b),
                    on_drag_started=self._on_drag_started,
                    on_dismissed=self._on_dismissed,
                )
        except Exception as exc:  # Re-raising the panel is cosmetic; the poll timer keeps running.
            logger.debug("Failed to re-raise native drag panel: %s", exc)

    def _on_drag_started(self) -> None:
        self.drag_completed.emit()
        self._poll_count = 0
        self._poll_timer.start()

    def _on_dismissed(self) -> None:
        self._showing = False
        self._poll_timer.stop()
        self.dismissed.emit()

    def _poll_fda(self) -> None:
        from ..platform.macos_sandbox import has_full_disk_access

        self._poll_count += 1
        if has_full_disk_access():
            self._poll_timer.stop()
            self._showing = False
            try:
                from ..platform.macos_native_drag_panel import hide_native_panel
                hide_native_panel()
            except Exception as exc:  # Panel may already be gone; access was granted regardless.
                logger.debug("Failed to hide native drag panel after grant: %s", exc)
            self.granted.emit()
        elif self._poll_count >= self._POLL_MAX:
            self._poll_timer.stop()
