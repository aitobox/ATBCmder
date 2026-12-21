"""
Window state: appearance changes, global-hotkey status, update checks,
system tray and tracked geometry.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os
import sys

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtWidgets import QApplication, QToolBar, QSystemTrayIcon

from ..core.i18n import tr
from ..utils.qt_utils import retire_cancelled_thread, safe_disconnect
from .. import __version__
from .main_window_hotkeys import GlobalHotkeyWorker, _qt_key_to_pynput

# Keep the logger name these methods had inside ``main_window``.
logger = logging.getLogger("atbcmder.ui.main_window")


class WindowStateMixin:
    """Window state: appearance, global-hotkey status, update checks, tray and geometry. Mixed into ``MainWindow``."""

    def _apply_native_titlebar_style(self, theme: str | None = None) -> None:
        if sys.platform != "darwin":
            return
        from ..core.theme_manager import ThemeManager
        from ..platform.macos import apply_macos_titlebar_style

        tm = ThemeManager.instance()
        current_theme = theme or tm.get_theme()
        apply_macos_titlebar_style(
            self,
            unified=(current_theme == "stylish"),
            background_hex=tm.tokens().window,
        )
        self._sync_macos_centered_title()

    def _sync_macos_centered_title(self) -> None:
        if sys.platform != "darwin":
            return
        if not self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            return
        from ..platform.macos import sync_macos_centered_title

        sync_macos_centered_title(
            self,
            title=self.windowTitle(),
            file_path=self.windowFilePath(),
            active=self.isActiveWindow(),
        )

    def _on_appearance_changed(self, theme: str) -> None:
        if not getattr(self, "_init_complete", False):
            return
        self._apply_native_titlebar_style(theme)
        self.apply_toolbar_appearance()
        self.apply_middle_toolbar_appearance()
        self._update_license_badge(self._license_svc.check())
        self._apply_footer_metrics()

    def _update_global_hotkey_status(self) -> None:
        """Starts or stops the global hotkey listener based on configuration.

        The hotkey is stored in Qt portable-text format (e.g. ``Ctrl+Alt+H``)
        under ``ui/global_hotkey`` and converted to pynput format on the fly.
        On macOS, Qt's portable text maps ``Ctrl`` → Command (⌘), ``Meta`` →
        Control (⌃), ``Alt`` → Option (⌥).
        """
        minimize_enabled = self._minimize_to_tray_enabled
        if minimize_enabled:
            qt_key = self._cfg.get("ui", "global_hotkey", default="Ctrl+Alt+H")
            pynput_key = _qt_key_to_pynput(qt_key)
            if not pynput_key:
                logger.warning("Invalid global hotkey '%s', falling back to default.", qt_key)
                pynput_key = "<cmd>+<alt>+h"
            # Restart worker if key changed or not running
            current_key = getattr(self.hotkey_worker, "hotkey_str", None)
            if not self.hotkey_worker or not self.hotkey_worker.isRunning() or current_key != pynput_key:
                if self.hotkey_worker:
                    old_worker, self.hotkey_worker = self.hotkey_worker, None
                    safe_disconnect(old_worker.hotkey_triggered, self._on_global_hotkey)
                    if old_worker.isRunning():
                        old_worker.stop()
                    retire_cancelled_thread(old_worker, wait_ms=500)
                self.hotkey_worker = GlobalHotkeyWorker(pynput_key, self)
                self.hotkey_worker.hotkey_triggered.connect(self._on_global_hotkey)
                self.hotkey_worker.start()
        else:
            if self.hotkey_worker:
                old_worker, self.hotkey_worker = self.hotkey_worker, None
                safe_disconnect(old_worker.hotkey_triggered, self._on_global_hotkey)
                if old_worker.isRunning():
                    old_worker.stop()
                retire_cancelled_thread(old_worker, wait_ms=500)

    def _on_global_hotkey(self) -> None:
        """Toggle the visibility of the main window."""
        import time
        now = time.monotonic()
        if hasattr(self, "_last_hotkey_time") and (now - self._last_hotkey_time < 0.35):
            return
        self._last_hotkey_time = now

        if QApplication.activeModalWidget() is not None:
            return

        try:
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self._hide_to_tray()
            else:
                self.restore_or_activate_window()
        finally:
            self._last_hotkey_time = time.monotonic()

    def _check_for_updates_on_startup(self) -> None:
        """Update last recorded version on startup without auto-showing dialogs."""
        last_version = self._cfg.get("System/LastVersion", default="")
        if last_version != __version__:
            self._cfg.set("System/LastVersion", __version__)
            self._cfg.save()

    def _show_whats_new(self) -> None:
        self._show_release_notes(from_version=None)

    def _on_tray_icon_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self._hide_to_tray()
            else:
                self.restore_or_activate_window()
        elif reason == QSystemTrayIcon.ActivationReason.Context:
            self._tray_menu_active = True
            if sys.platform == "darwin":
                from ..platform.macos import activate_app
                activate_app()
            from PySide6.QtGui import QCursor
            self.tray_menu.popup(QCursor.pos())

    def _on_tray_menu_hidden(self) -> None:
        QTimer.singleShot(250, self._clear_tray_menu_active)

    def _clear_tray_menu_active(self) -> None:
        self._tray_menu_active = False

    def _update_tracked_geometry(self) -> None:
        """Update tracked normal geometry and maximized state for reliable tray restore."""
        if getattr(self, "_is_restoring_from_tray", False):
            return
        if self.isMaximized():
            self._was_maximized = True
        elif not self.isMinimized() and self.isVisible():
            self._was_maximized = False
            geo = self.normalGeometry() if self.isMaximized() else self.geometry()
            if not geo.isEmpty():
                self._last_normal_geometry = geo

    def _hide_to_tray(self) -> None:
        self._update_tracked_geometry()
        self.hide()

    def restore_or_activate_window(self) -> None:
        self._tray_menu_active = False
        _is_test = "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST"))
        if sys.platform == "darwin" and not _is_test:
            from ..platform.macos import activate_app, set_dock_icon_visible
            if self._minimize_to_tray_enabled:
                set_dock_icon_visible(True)
            activate_app()

        target_geom = self._last_normal_geometry
        was_max = getattr(self, "_was_maximized", False)

        self._is_restoring_from_tray = True
        try:
            if was_max:
                self.showMaximized()
            else:
                self.showNormal()
                if target_geom and not target_geom.isEmpty():
                    from PySide6.QtGui import QGuiApplication
                    pos = target_geom.topLeft()
                    screen_valid = any(
                        s.geometry().adjusted(-50, -50, 50, 50).contains(pos)
                        for s in QGuiApplication.screens()
                    )
                    if screen_valid:
                        self.setGeometry(target_geom)
        finally:
            self._is_restoring_from_tray = False

        self._update_tracked_geometry()

        if sys.platform == "darwin" and not _is_test:
            from ..platform.macos import activate_app
            activate_app()
        self.activateWindow()
        self.raise_()
        # Use repaint() (synchronous) instead of update() (queued) so the window
        # content is painted immediately.  On macOS the activation-policy switch
        # (Accessory → Regular) can delay the normal paint cycle, causing a white
        # screen; processEvents() flushes any pending Cocoa paint events.
        # Skip in headless/test mode: Qt offscreen + macOS 15 can issue invalid
        # FocusWindowEvents toward a just-hidden window, causing SIGSEGV.
        if self.centralWidget():
            self.centralWidget().repaint()
        if sys.platform == "darwin" and not _is_test:
            QApplication.processEvents()

    def _update_tray_visibility(self, is_visible: bool | None = None) -> None:
        if is_visible is None:
            is_visible = self.isVisible()

        if sys.platform == "darwin":
            from ..platform.macos import set_dock_icon_visible
            if self._minimize_to_tray_enabled:
                set_dock_icon_visible(is_visible)

        if hasattr(self, "tray_icon") and self.tray_icon and QSystemTrayIcon.isSystemTrayAvailable():
            if hasattr(self, "action_tray_restore") and self.action_tray_restore:
                if is_visible:
                    self.action_tray_restore.setText(tr("Hide Main Window"))
                else:
                    self.action_tray_restore.setText(tr("Show Main Window"))
            if not is_visible and self._minimize_to_tray_enabled:
                self.tray_icon.show()
            else:
                self.tray_icon.hide()

    def _setup_mac_toolbar(self):
        """配置 macOS 原生融合工具栏"""
        toolbar = QToolBar("Main Toolbar", self)

        # Mac 上的工具栏通常不应该允许用户拖拽浮动
        toolbar.setMovable(False)
        # 防止用户右键不小心把工具栏隐藏了，导致融合效果消失
        toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)

        # 设置 Mac 风格的工具栏图标大小（通常是 24x24 或更大，视您的 UI 而定）
        toolbar.setIconSize(QSize(24, 24))
        # 让工具栏的图标和文字（如果有）显示更符合 Mac 习惯
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
