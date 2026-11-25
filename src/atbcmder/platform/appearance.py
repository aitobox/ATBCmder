"""Capability-checked native appearance observation with GUI-thread delivery."""
from __future__ import annotations

import logging
import sys
import weakref
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from atbcmder.core.theme_tokens import AppearanceState

logger = logging.getLogger(__name__)


def _remove_native_observers(observers: list[tuple[Any, Any]]) -> None:
    """Clean native tokens independently of the QObject's Python wrapper."""
    while observers:
        center, token = observers.pop()
        try:
            center.removeObserver_(token)
        except (AttributeError, RuntimeError, TypeError):
            logger.debug("Native appearance observer already unavailable", exc_info=True)


class AppearanceProvider(QObject):
    """Own system subscriptions and release their native observer tokens."""
    changed = Signal(object)
    _refresh_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._running = False
        self._observers: list[tuple[Any, Any]] = []
        observers = self._observers
        self.destroyed.connect(lambda *_: _remove_native_observers(observers))
        self._hints: Any = None
        self._last: AppearanceState | None = None
        self._refresh_requested.connect(self._notify, Qt.ConnectionType.QueuedConnection)

    def read(self) -> AppearanceState:
        app = QApplication.instance()
        dark = bool(app and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
        if sys.platform == "darwin":
            try:
                return self._read_macos(dark)
            except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):
                logger.debug("Native appearance unavailable; using semantic fallback", exc_info=True)
        return AppearanceState(dark=dark)

    def _read_macos(self, dark: bool) -> AppearanceState:
        import AppKit
        workspace = AppKit.NSWorkspace.sharedWorkspace()
        space = AppKit.NSColorSpace.sRGBColorSpace()
        colors: dict[str, str] = {}

        def hex_color(name: str, background: str) -> str:
            color = getattr(AppKit.NSColor, name)().colorUsingColorSpace_(space)
            if color is None:
                raise ValueError("Color has no sRGB representation")
            alpha = float(color.alphaComponent())
            channels = (color.redComponent(), color.greenComponent(), color.blueComponent())
            base = [int(background[i:i + 2], 16) for i in (1, 3, 5)]
            return "#" + "".join(f"{max(0, min(255, round(float(c) * 255 * alpha + b * (1 - alpha)))):02X}" for c, b in zip(channels, base, strict=True))

        background = "#1E1E20" if dark else "#FFFFFF"
        for role, name in (("window", "windowBackgroundColor"), ("surface", "controlBackgroundColor"),
                           ("text", "labelColor"), ("secondary", "secondaryLabelColor"),
                           ("selection", "selectedContentBackgroundColor"),
                           ("selection_text", "alternateSelectedControlTextColor"), ("separator", "separatorColor")):
            try:
                colors[role] = hex_color(name, colors.get("surface", background))
            except (AttributeError, TypeError, ValueError):
                logger.debug("Native color %s unavailable", name)
        def preference(name: str) -> bool:
            method = getattr(workspace, name, None)
            return bool(method()) if method is not None else False
        return AppearanceState(
            dark=dark, accent=hex_color("controlAccentColor", background),
            high_contrast=preference("accessibilityDisplayShouldIncreaseContrast"),
            reduce_motion=preference("accessibilityDisplayShouldReduceMotion"),
            reduce_transparency=preference("accessibilityDisplayShouldReduceTransparency"),
            system_colors=colors,
        )

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        app = QApplication.instance()
        if app:
            self._hints = app.styleHints()
            self._hints.colorSchemeChanged.connect(self.request_refresh)
            app.aboutToQuit.connect(self.stop)
        if sys.platform == "darwin":
            try:
                import AppKit
                entries = (
                    (AppKit.NSNotificationCenter.defaultCenter(), AppKit.NSSystemColorsDidChangeNotification),
                    (AppKit.NSWorkspace.sharedWorkspace().notificationCenter(), AppKit.NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification),
                )
                provider_ref = weakref.ref(self)

                def native_changed(notification: Any) -> None:
                    provider = provider_ref()
                    if provider is not None and isValid(provider):
                        provider.request_refresh()

                for center, name in entries:
                    token = center.addObserverForName_object_queue_usingBlock_(name, None, None, native_changed)
                    self._observers.append((center, token))
            except (ImportError, AttributeError, RuntimeError, TypeError):
                logger.debug("Native appearance notifications unavailable", exc_info=True)

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._hints is not None:
            try:
                self._hints.colorSchemeChanged.disconnect(self.request_refresh)
            except (RuntimeError, TypeError):
                pass
            self._hints = None
        app = QApplication.instance()
        if app is not None:
            try:
                app.aboutToQuit.disconnect(self.stop)
            except (RuntimeError, TypeError):
                pass
        _remove_native_observers(self._observers)

    def request_refresh(self, *args: Any) -> None:
        self._refresh_requested.emit()

    @Slot()
    def _notify(self) -> None:
        if self._running:
            state = self.read()
            if state != self._last:
                self._last = state
                self.changed.emit(state)
