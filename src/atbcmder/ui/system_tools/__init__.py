"""System tools UI components for ATBCmder.

Provides the toolbar HUD StatusBarWidget, floating quick-glance StatusPopup,
and system utility panels (Disk Analyzer, Cleaner, Uninstaller, System Monitor).
"""

from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel, DiskTreeModel
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.ui.system_tools.status_popup import StatusPopup
from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
from atbcmder.ui.system_tools.treemap_widget import (
    TreemapItem,
    TreemapWidget,
    compute_squarified_layout,
)

from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel

__all__ = [
    "DiskAnalyzePanel",
    "DiskTreeModel",
    "StatusBarWidget",
    "StatusPopup",
    "SystemStatusPanel",
    "TreemapItem",
    "TreemapWidget",
    "UninstallPanel",
    "compute_squarified_layout",
]

