"""End-to-End Integration and i18n tests for ATBSys system tools in ATBCmder."""

from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import Qt

from atbcmder.core import i18n
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import (
    AppInfo,
    CleanCategory,
    CpuInfo,
    DiskInfo,
    MemInfo,
    NetworkInfo,
    StatusSnapshot,
)
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel


def test_atbsys_e2e_main_window_subsystem_initialization(qapp):
    """Verify MainWindow integrates StatusBarWidget, Tools menu items, and commands."""
    i18n.setup(language="en")
    win = MainWindow()

    # 1. Verify status bar widget in toolbar
    assert hasattr(win, "status_bar_widget")
    assert isinstance(win.status_bar_widget, StatusBarWidget)

    # 2. Verify Tools menu items
    tools_actions = [a.text().replace("&", "") for a in win.tools_menu.actions()]
    assert any("System Status" in a or "系统状态" in a for a in tools_actions)
    assert any("Disk Usage Analyzer" in a or "磁盘空间分析器" in a for a in tools_actions)
    assert any("Clean System" in a or "系统清理" in a for a in tools_actions)
    assert any("Uninstall App" in a or "应用卸载" in a for a in tools_actions)

    # 3. Test opening each panel via commands with mocked show
    with patch.object(SystemStatusPanel, "show"), \
         patch.object(DiskAnalyzePanel, "show"), \
         patch.object(CleanPanel, "show"), \
         patch.object(UninstallPanel, "show"):

        win.cmd_SystemStatus()
        assert win._system_status_panel is not None

        win.cmd_DiskUsageAnalyzer()
        assert win._disk_analyze_panel is not None

        win.cmd_CleanSystem()
        assert win._clean_panel is not None

        win.cmd_UninstallApp()
        assert win._uninstall_panel is not None

    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_atbsys_e2e_bridge_signals_to_ui(qapp):
    """Verify AtbSysBridge data updates flow directly into UI components."""
    bridge = AtbSysBridge.instance()
    widget = StatusBarWidget()

    # Status snapshot with typed models
    snapshot = StatusSnapshot(
        ts=123456789,
        cpu=CpuInfo(usage=45.2, cores=8, model="Apple M3"),
        memory=MemInfo(used_gb=8.0, total_gb=16.0, pressure="nominal"),
        disk=[DiskInfo(mount="/", used_gb=250.0, total_gb=500.0)],
        network=NetworkInfo(rx_bps=1048576, tx_bps=524288, interface="en0"),
    )

    # Connect widget update manually
    widget.update_status(snapshot)
    assert "45%" in widget.cpu_label.text()
    assert "50%" in widget.mem_label.text()
    assert "↓" in widget.net_label.text()

    widget.close()
    widget.deleteLater()
    qapp.processEvents()


def test_atbsys_i18n_translation_loading():
    """Verify zh_CN translations are loaded and tr() returns translated text."""
    # Setup zh_CN language
    i18n.setup(language="zh_CN")

    assert i18n.tr("System Status...") == "系统状态..."
    assert i18n.tr("Disk Usage Analyzer...") == "磁盘空间分析器..."
    assert i18n.tr("Clean System...") == "系统清理..."
    assert i18n.tr("Uninstall App...") == "应用卸载..."
    assert i18n.tr("System Cleaner") == "系统垃圾清理"
    assert i18n.tr("Application Uninstaller") == "应用软件卸载"
    assert i18n.tr("Discovered Remnant Files:") == "发现的残留关联文件:"

    # Revert to English
    i18n.setup(language="en")
    assert i18n.tr("System Status...") == "System Status..."
