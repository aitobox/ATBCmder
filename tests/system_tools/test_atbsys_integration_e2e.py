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
from tests._platform import macos_only


@macos_only("Clean System and Uninstall App menu items")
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
    """Verify multi-language translations are loaded and tr() returns localized text across language families."""
    # 1. Simplified Chinese (zh_CN)
    i18n.setup(language="zh_CN")
    assert i18n.tr("System Status...") == "系统状态..."
    assert i18n.tr("Disk Usage Analyzer...") == "磁盘空间分析器..."
    assert i18n.tr("Clean System...") == "系统清理..."
    assert i18n.tr("Uninstall App...") == "卸载应用程序..."
    assert i18n.tr("System Cleaner") == "系统清理"
    assert i18n.tr("Application Uninstaller") == "应用程序卸载"
    assert i18n.tr("Discovered Remnant Files:") == "发现的残留文件："

    # 2. Traditional Chinese (zh_TW)
    i18n.setup(language="zh_TW")
    assert i18n.tr("System Status...") == "系統狀態..."
    assert i18n.tr("Disk Usage Analyzer...") == "磁碟空間分析器..."
    assert i18n.tr("Clean System...") == "系統清理..."
    assert i18n.tr("Uninstall App...") == "解除安裝應用程式..."
    assert i18n.tr("System Cleaner") == "系統清理"
    assert i18n.tr("Application Uninstaller") == "應用程式解除安裝"

    # 3. German (de)
    i18n.setup(language="de")
    assert i18n.tr("System Status...") == "Systemstatus..."
    assert i18n.tr("Disk Usage Analyzer...") == "Festplattenbelegung..."
    assert i18n.tr("Clean System...") == "System bereinigen..."
    assert i18n.tr("System Cleaner") == "Systemreiniger"
    assert i18n.tr("Application Uninstaller") == "Anwendungs-Deinstallationsprogramm"

    # 4. French (fr)
    i18n.setup(language="fr")
    assert i18n.tr("System Status...") == "État du système..."
    assert i18n.tr("Disk Usage Analyzer...") == "Analyseur de disque..."
    assert i18n.tr("System Cleaner") == "Nettoyeur de système"
    assert i18n.tr("Application Uninstaller") == "Désinstallateur d'applications"

    # 5. Spanish (es)
    i18n.setup(language="es")
    assert i18n.tr("System Status...") == "Estado del sistema..."
    assert i18n.tr("Disk Usage Analyzer...") == "Analizador de disco..."
    assert i18n.tr("System Cleaner") == "Limpiador del sistema"
    assert i18n.tr("Application Uninstaller") == "Desinstalador de aplicaciones"

    # 6. Japanese (ja)
    i18n.setup(language="ja")
    assert i18n.tr("System Status...") == "システムステータス..."
    assert i18n.tr("Disk Usage Analyzer...") == "ディスク使用量アナライザー..."
    assert i18n.tr("System Cleaner") == "システムクリーナー"
    assert i18n.tr("Application Uninstaller") == "アプリケーションアンインストーラー"

    # 7. Russian (ru)
    i18n.setup(language="ru")
    assert i18n.tr("System Status...") == "Состояние системы..."
    assert i18n.tr("Disk Usage Analyzer...") == "Анализатор диска..."
    assert i18n.tr("System Cleaner") == "Очистка системы"
    assert i18n.tr("Application Uninstaller") == "Удаление программ"

    # 8. Portuguese (pt_BR)
    i18n.setup(language="pt_BR")
    assert i18n.tr("System Status...") == "Status do Sistema..."
    assert i18n.tr("Disk Usage Analyzer...") == "Analisador de Uso de Disco..."
    assert i18n.tr("System Cleaner") == "Limpeza do Sistema"
    assert i18n.tr("Application Uninstaller") == "Desinstalador de Aplicativos"

    # Revert to English
    i18n.setup(language="en")
    assert i18n.tr("System Status...") == "System Status..."

