"""
System status widget and tool panels (disk usage, recent changes, cleaner, uninstaller).

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import os
from typing import Any

from shiboken6 import isValid as shiboken_is_valid

from ..core.i18n import tr
from ..utils.path_utils import real_home
from .main_window_support import _safe_delete_later


class ToolPanelsMixin:
    """System status widget and tool panels (disk usage, recent changes, cleaner, uninstaller). Mixed into ``MainWindow``."""

    # ------------------------------------------------------------------
    # License badge helpers
    # ------------------------------------------------------------------

    def cmd_SystemStatus(self) -> None:
        """Open system status panel dialog."""
        self._open_system_status_panel()

    def _toolbar_status_widget_active(self) -> bool:
        """Return True when the toolbar status capsule is shown on a visible toolbar."""
        if not getattr(self, "_status_widget_visible", True):
            return False
        toolbar = getattr(self, "main_toolbar", None)
        if toolbar is not None and toolbar.isHidden():
            return False
        return True

    def _sync_status_watch(self) -> None:
        """Start or stop AtbSysBridge status streaming to match toolbar visibility."""
        bridge = getattr(self, "_atbsys_bridge", None)
        if bridge is None:
            return
        consumer = getattr(self, "_status_watch_consumer", f"toolbar:{id(self)}")
        if self._toolbar_status_widget_active():
            from atbcmder.core.atbsys import bridge as atbsys_bridge_mod
            if atbsys_bridge_mod.is_auto_status_watch_allowed():
                bridge.acquire_status_watch(consumer)
        else:
            bridge.release_status_watch(consumer)

    def set_status_widget_visible(self, visible: bool) -> None:
        """Set visibility of System Status capsule widget in toolbar."""
        self._status_widget_visible = bool(visible)
        # Sync all registered cm_VisSystemStatus actions
        for action in self._cmd_actions.get("cm_VisSystemStatus", []):
            signals_blocked = action.blockSignals(True)
            action.setChecked(self._status_widget_visible)
            action.blockSignals(signals_blocked)
        self._cfg.set("ui", "status_widget_visible", self._status_widget_visible)
        self._cfg.save()
        if not self._status_widget_visible:
            widget = getattr(self, "status_bar_widget", None)
            if widget is not None:
                widget.hide_popup()
        self._position_toolbar_right_widgets()
        self._sync_status_watch()

    def cmd_VisSystemStatus(self) -> None:
        """Toggle visibility of System Status capsule widget in toolbar."""
        self.set_status_widget_visible(not getattr(self, "_status_widget_visible", True))

    def _on_status_widget_hide_requested(self) -> None:
        """Handle request to hide status bar widget from its context menu or close button."""
        self.set_status_widget_visible(False)
        if hasattr(self, "_show_panel_message"):
            self._show_panel_message(
                tr("System status monitor hidden. Re-enable via View menu or toolbar right-click.")
            )

    def _cached_tool_panel(self, attr: str) -> Any:
        """Return the live, visible tool panel cached in ``self.<attr>``, else None.

        System-tool panels use ``WA_DeleteOnClose``: after the user closes one,
        its C++ object is gone but this attribute still holds a truthy Python
        wrapper, and touching it raises ``RuntimeError``. Dead wrappers and
        hidden-but-alive panels are dropped here so the caller can recreate them.
        """
        panel = getattr(self, attr, None)
        if panel is None:
            return None
        if not shiboken_is_valid(panel):
            setattr(self, attr, None)
            return None
        if not panel.isVisible():
            _safe_delete_later(panel)
            setattr(self, attr, None)
            return None
        return panel

    def _open_system_status_panel(self) -> None:
        """Open or activate SystemStatusPanel dialog."""
        from .system_tools.system_status_panel import SystemStatusPanel
        panel = self._cached_tool_panel("_system_status_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return

        self._system_status_panel = SystemStatusPanel(parent=self)
        self._system_status_panel.show()

    def cmd_DiskUsageAnalyzer(self) -> None:
        """Open disk usage analyzer dialog for active panel directory."""
        path = ""
        if self.active_panel and self.active_panel.current_model():
            path = self.active_panel.current_model().current_path
        self._open_disk_analyze_panel(path or real_home())

    def cmd_DiskBenchmark(self) -> None:
        """Measure disk speed in the active panel's folder (local folders only)."""
        from .disk_benchmark_dialog import DiskBenchmarkDialog

        model = self.active_panel.current_model() if self.active_panel else None
        path = getattr(model, "current_path", "") or ""
        if not path or "://" in path or not os.path.isdir(path):
            path = real_home()
        dlg = DiskBenchmarkDialog(self, folder=path)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def _open_disk_analyze_panel(self, target_path: str | None = None) -> Any:
        """Open or activate DiskAnalyzePanel dialog."""
        from .system_tools.disk_analyze_panel import DiskAnalyzePanel
        if not target_path:
            if self.active_panel and self.active_panel.current_model():
                target_path = self.active_panel.current_model().current_path
            else:
                target_path = real_home()

        panel = self._cached_tool_panel("_disk_analyze_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            if target_path and target_path != panel.target_path:
                panel.start_analyze(target_path)
            return panel

        self._disk_analyze_panel = DiskAnalyzePanel(target_path=target_path, parent=self, auto_start=True)
        self._disk_analyze_panel.open_in_panel_requested.connect(self._navigate_to_file)
        self._disk_analyze_panel.show()
        return self._disk_analyze_panel

    def cmd_RecentChanges(self) -> None:
        """Open or activate the read-only recent-change search."""
        self._open_recent_changes_panel()

    def _open_recent_changes_panel(self) -> Any:
        from .system_tools.recent_changes_panel import RecentChangesPanel

        panel = self._cached_tool_panel("_recent_changes_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return panel
        self._recent_changes_panel = RecentChangesPanel(parent=self)
        self._recent_changes_panel.open_in_panel_requested.connect(self._navigate_to_file)
        self._recent_changes_panel.show()
        return self._recent_changes_panel

    def cmd_CleanSystem(self) -> None:
        """Open system cleaner dialog."""
        from atbcmder.platform.capabilities import feature_available, notify_feature_unavailable
        if not feature_available("system_clean"):
            notify_feature_unavailable(self, tr("Clean System"))
            return
        self._open_clean_panel()

    def _open_clean_panel(self) -> Any:
        """Open or activate CleanPanel dialog."""
        from .system_tools.clean_panel import CleanPanel

        panel = self._cached_tool_panel("_clean_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return panel

        self._clean_panel = CleanPanel(parent=self)
        self._clean_panel.open_in_panel_requested.connect(self._navigate_to_file)
        self._clean_panel.show()
        return self._clean_panel

    def cmd_UninstallApp(self) -> None:
        """Open application uninstaller dialog."""
        from atbcmder.platform.capabilities import feature_available, notify_feature_unavailable
        if not feature_available("app_uninstall"):
            notify_feature_unavailable(self, tr("Uninstall App"))
            return
        self._open_uninstall_panel()

    def _open_uninstall_panel(self) -> Any:
        """Open or activate UninstallPanel dialog."""
        from .system_tools.uninstall_panel import UninstallPanel

        panel = self._cached_tool_panel("_uninstall_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return panel

        self._uninstall_panel = UninstallPanel(parent=self, auto_load=True)
        self._uninstall_panel.show()
        return self._uninstall_panel

    def cmd_License(self) -> None:
        from atbcmder.platform.capabilities import feature_available
        if not feature_available("storekit_licensing"):
            # Free Linux edition: no StoreKit, point to the macOS edition instead.
            self.cmd_GetMacOSVersion()
            return
        self._open_paywall_dialog()

    def _open_paywall_dialog(self) -> None:
        from .paywall_dialog import PaywallDialog
        dlg = PaywallDialog(self)
        dlg.exec()
