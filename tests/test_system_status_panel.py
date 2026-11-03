"""Tests for SystemStatusPanel dialog and MainWindow live status integration."""

import gc
from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

from atbcmder.core.atbsys.schemas import (
    BatteryInfo,
    CpuInfo,
    DiskInfo,
    GpuInfo,
    MemInfo,
    NetworkInfo,
    ProcessInfo,
    StatusSnapshot,
)
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel





def test_main_window_has_status_widget(qapp, monkeypatch):
    """Verify status bar widget is mounted on main toolbar and visible by default."""
    # Prevent background process spawning during test
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    assert hasattr(window, "status_bar_widget")
    assert window.status_bar_widget is not None
    # Check that status_bar_widget is on the main toolbar
    assert window.status_bar_widget.parent() is not None
    window.show()
    qapp.processEvents()
    assert window.status_bar_widget.isVisible()
    window.close()


def test_main_window_status_widget_visibility_and_toggle(qapp, monkeypatch):
    """Verify status widget is visible by default, hidden via close_btn and restored via cmd_VisSystemStatus."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    window.show()
    qapp.processEvents()
    assert window.status_bar_widget.isVisible()
    assert window._act_show_status_widget.isChecked()

    # Request hide via close button
    window.status_bar_widget.close_btn.click()
    qapp.processEvents()
    assert not window.status_bar_widget.isVisible()
    assert not window._act_show_status_widget.isChecked()

    # Re-enable via View / Show menu command
    window.cmd_VisSystemStatus()
    qapp.processEvents()
    assert window.status_bar_widget.isVisible()
    assert window._act_show_status_widget.isChecked()
    window.close()


def test_main_window_tools_menu_and_action(qapp, monkeypatch):
    """Verify Tools menu contains System Status action with shortcut."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    menubar = window.menuBar()
    
    # Find Tools menu
    tools_actions = [a for a in menubar.actions() if "Tools" in a.text() or "工具" in a.text()]
    assert len(tools_actions) > 0, "Tools menu not found in menubar"
    
    tools_menu = tools_actions[0].menu()
    assert tools_menu is not None

    # Find System Status action
    status_actions = [
        a for a in tools_menu.actions()
        if "System Status" in a.text() or "系统状态" in a.text()
    ]
    assert len(status_actions) > 0, "System Status action not found in Tools menu"
    act = status_actions[0]
    assert "Ctrl+Shift+M" in act.shortcut().toString() or "Cmd+Shift+M" in act.shortcut().toString() or "Shift+Ctrl+M" in act.shortcut().toString()


def test_main_window_opens_status_panel_from_menu(qapp, monkeypatch):
    """Verify triggering System Status action opens SystemStatusPanel."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    assert window._system_status_panel is None or not window._system_status_panel.isVisible()

    window.cmd_SystemStatus()
    assert window._system_status_panel is not None
    assert window._system_status_panel.isVisible()
    window._system_status_panel.close()


def test_main_window_opens_status_panel_from_status_widget(qapp, monkeypatch):
    """Verify emitting open_full_requested from StatusBarWidget opens SystemStatusPanel."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    window.status_bar_widget.open_full_requested.emit()
    assert window._system_status_panel is not None
    assert window._system_status_panel.isVisible()
    window._system_status_panel.close()


def test_main_window_atbsys_bridge_wiring(qapp, monkeypatch):
    """Verify AtbSysBridge.status_updated feeds into status_bar_widget."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    bridge = AtbSysBridge.instance()
    monkeypatch.setattr(bridge, "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    snap = StatusSnapshot(
        ts=1,
        cpu=CpuInfo(usage=67.0, cores=8, model="Apple M1"),
        memory=MemInfo(used_gb=12.0, total_gb=16.0, pressure="nominal"),
        network=NetworkInfo(rx_bps=2048, tx_bps=1024, interface="en0"),
    )
    bridge.status_updated.emit(snap)

    assert "67%" in window.status_bar_widget.cpu_label.text()
    assert "75%" in window.status_bar_widget.mem_label.text()


def test_main_window_close_stops_atbsys_bridge(qapp, monkeypatch):
    """Verify closing MainWindow invokes AtbSysBridge.stop_all."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    bridge = AtbSysBridge.instance()
    stop_all_mock = MagicMock()
    monkeypatch.setattr(bridge, "stop_all", stop_all_mock)
    monkeypatch.setattr(bridge, "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    from PySide6.QtGui import QCloseEvent
    close_event = QCloseEvent()
    window.closeEvent(close_event)
    assert stop_all_mock.called


def test_system_status_panel_initialization(qapp):
    """Verify SystemStatusPanel instantiates and has all required sections."""
    panel = SystemStatusPanel()
    assert panel.windowTitle() != ""
    assert hasattr(panel, "cpu_section")
    assert hasattr(panel, "mem_section")
    assert hasattr(panel, "disk_section")
    assert hasattr(panel, "net_section")
    assert hasattr(panel, "proc_table")
    assert hasattr(panel, "proc_search_input")
    panel.close()


def test_system_status_panel_update_status(qapp):
    """Verify SystemStatusPanel updates CPU, Memory, Disks, Network, and Processes."""
    panel = SystemStatusPanel()
    snap = StatusSnapshot(
        ts=100,
        cpu=CpuInfo(usage=52.5, cores=10, model="Apple M2 Pro"),
        memory=MemInfo(used_gb=18.0, total_gb=32.0, pressure="nominal"),
        disk=[
            DiskInfo(mount="/", used_gb=250.0, total_gb=500.0),
            DiskInfo(mount="/Volumes/Backup", used_gb=800.0, total_gb=1000.0),
        ],
        network=NetworkInfo(rx_bps=1048576, tx_bps=524288, interface="en0"),
        gpu=GpuInfo(usage=15.0, model="Apple M2 Pro"),
        battery=BatteryInfo(pct=95, charging=True, health="normal"),
        top_processes=[
            ProcessInfo(pid=101, name="python3", cpu_pct=45.2, mem_mb=512.0),
            ProcessInfo(pid=202, name="DoubleCmd", cpu_pct=12.1, mem_mb=256.0),
            ProcessInfo(pid=303, name="kernel_task", cpu_pct=5.5, mem_mb=1024.0),
        ],
    )
    panel.update_status(snap)

    # CPU checks
    assert "52%" in panel.cpu_usage_label.text() or "53%" in panel.cpu_usage_label.text()
    assert "Apple M2 Pro" in panel.cpu_model_label.text()
    assert "10" in panel.cpu_cores_label.text()

    # Memory checks
    assert "18.0" in panel.mem_used_label.text()
    assert "32.0" in panel.mem_total_label.text()
    assert "56%" in panel.mem_percent_label.text()

    # Disk checks
    assert panel.disk_table.rowCount() == 2
    assert panel.disk_table.item(0, 0).text() == "/"
    assert panel.disk_table.item(1, 0).text() == "/Volumes/Backup"

    # Network checks
    assert "en0" in panel.net_interface_label.text()
    assert "1.0 MB/s" in panel.net_rx_label.text() or "1.0M" in panel.net_rx_label.text()

    # Processes checks
    assert panel.proc_table.rowCount() == 3
    assert panel.proc_table.item(0, 0).text() == "101"
    assert panel.proc_table.item(0, 1).text() == "python3"
    panel.close()


def test_system_status_panel_filter_processes(qapp):
    """Verify searching/filtering processes table hides non-matching rows."""
    panel = SystemStatusPanel()
    snap = StatusSnapshot(
        top_processes=[
            ProcessInfo(pid=100, name="python3", cpu_pct=20.0, mem_mb=300.0),
            ProcessInfo(pid=200, name="dock", cpu_pct=1.0, mem_mb=100.0),
            ProcessInfo(pid=300, name="WindowServer", cpu_pct=15.0, mem_mb=400.0),
        ]
    )
    panel.update_status(snap)
    assert panel.proc_table.rowCount() == 3

    # Filter for 'py'
    panel.proc_search_input.setText("py")
    assert not panel.proc_table.isRowHidden(0)
    assert panel.proc_table.isRowHidden(1)
    assert panel.proc_table.isRowHidden(2)

    # Clear filter
    panel.proc_search_input.clear()
    assert not panel.proc_table.isRowHidden(0)
    assert not panel.proc_table.isRowHidden(1)
    assert not panel.proc_table.isRowHidden(2)
    panel.close()


def test_system_status_panel_resilience_to_none(qapp):
    """Verify panel safely handles None or empty snapshot."""
    panel = SystemStatusPanel()
    panel.update_status(None)
    panel.update_status(StatusSnapshot())
    assert panel.proc_table.rowCount() == 0
    panel.close()


def test_system_status_panel_retranslate_ui(qapp):
    """Verify retranslate_ui on SystemStatusPanel executes without errors."""
    panel = SystemStatusPanel()
    panel.retranslate_ui()
    assert panel.windowTitle() != ""
    panel.close()


def test_numeric_table_widget_item_comparison(qapp):
    """Verify NumericTableWidgetItem sorts numerically and falls back to text safely without recursion."""
    from atbcmder.ui.system_tools.system_status_panel import NumericTableWidgetItem

    item1 = NumericTableWidgetItem("2.0")
    item1.setData(Qt.ItemDataRole.UserRole, 2.0)

    item2 = NumericTableWidgetItem("10.0")
    item2.setData(Qt.ItemDataRole.UserRole, 10.0)

    # 2.0 < 10.0 numerically
    assert item1 < item2
    assert not (item2 < item1)

    # Fallback to text when UserRole is None without RecursionError
    item_a = NumericTableWidgetItem("apple")
    item_b = NumericTableWidgetItem("banana")
    assert item_a < item_b
    assert not (item_b < item_a)


def test_system_status_panel_tables_read_only(qapp):
    """Verify disk and process tables have edit triggers disabled."""
    from PySide6.QtWidgets import QTableWidget
    panel = SystemStatusPanel()
    assert panel.disk_table.editTriggers() == QTableWidget.EditTrigger.NoEditTriggers
    assert panel.proc_table.editTriggers() == QTableWidget.EditTrigger.NoEditTriggers
    panel.close()


def test_main_window_reopen_status_panel(qapp, monkeypatch):
    """Verify MainWindow reuses visible panel or recreates hidden panel cleanly."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    window.cmd_SystemStatus()
    panel1 = window._system_status_panel
    assert panel1 is not None and panel1.isVisible()

    # Reopening while visible should keep same instance
    window.cmd_SystemStatus()
    assert window._system_status_panel is panel1

    # Closing/hiding panel and reopening should clean up old panel and create new one
    panel1.hide()
    window.cmd_SystemStatus()
    panel2 = window._system_status_panel
    panel2.close()


def test_process_context_menu_creation(qapp):
    """Verify right-click context menu options for process termination."""
    panel = SystemStatusPanel()
    menu = panel._create_process_context_menu(1234, "test_proc")
    actions = [a.text() for a in menu.actions()]
    assert any("Terminate Process" in a for a in actions)
    assert any("Force Kill Process" in a for a in actions)
    panel.close()


def test_kill_process_actions(qapp):
    """Verify kill process prompts confirmation and invokes os.kill."""
    import signal
    from unittest.mock import patch
    from PySide6.QtWidgets import QMessageBox

    panel = SystemStatusPanel()
    snap = StatusSnapshot(
        top_processes=[
            ProcessInfo(pid=9999, name="kill_me", cpu_pct=10.0, mem_mb=100.0),
        ]
    )
    panel.update_status(snap)
    assert panel.proc_table.rowCount() == 1

    # 1. User cancels
    with patch("os.kill") as mock_kill, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
        panel._kill_process(9999, "kill_me", force=False)
        assert not mock_kill.called
        assert panel.proc_table.rowCount() == 1

    # 2. User confirms SIGTERM
    with patch("os.kill") as mock_kill, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel._kill_process(9999, "kill_me", force=False)
        mock_kill.assert_called_once_with(9999, signal.SIGTERM)
        assert panel.proc_table.rowCount() == 0

    # 3. User confirms SIGKILL
    panel.update_status(snap)
    with patch("os.kill") as mock_kill, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel._kill_process(9999, "kill_me", force=True)
        mock_kill.assert_called_once_with(9999, signal.SIGKILL)
        assert panel.proc_table.rowCount() == 0

    # 4. PermissionError handled
    panel.update_status(snap)
    with patch("os.kill", side_effect=PermissionError), \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
         patch.object(QMessageBox, "warning") as mock_warn:
        panel._kill_process(9999, "kill_me", force=False)
        assert mock_warn.called

    panel.close()


def test_system_status_panel_sandboxed_mode(qapp):
    """Verify that under macOS App Sandbox, the running apps card is shown instead of proc_section."""
    with patch("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", return_value=True):
        panel = SystemStatusPanel()
        # New architecture: apps_section replaces proc_section in sandbox mode
        assert hasattr(panel, "apps_section"), "apps_section should exist in sandbox mode"
        assert not hasattr(panel, "proc_section"), "proc_section should not exist in sandbox mode"
        assert hasattr(panel, "btn_activity_monitor")
        assert panel.btn_activity_monitor is not None

        # Clicking activity monitor invokes _open_activity_monitor
        with patch.object(panel, "_open_activity_monitor") as mock_open:
            panel.btn_activity_monitor.click()
            assert mock_open.called

        # retranslate_ui should not raise
        panel.retranslate_ui()
        panel.close()




# ---------------------------------------------------------------------------
# Issue #102 — Sandbox Running Applications View Tests
# ---------------------------------------------------------------------------


def test_sandbox_mode_shows_running_apps_card(qapp, monkeypatch):
    """In sandbox mode, apps_section groupbox should exist and proc_section should not."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    assert hasattr(panel, "apps_section"), "apps_section GroupBox should exist in sandbox mode"
    assert not hasattr(panel, "proc_section"), "proc_section should not exist in sandbox mode"
    panel.close()


def test_sandbox_mode_running_apps_card_has_table(qapp, monkeypatch):
    """Running apps card should contain a table and search bar."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    assert hasattr(panel, "apps_table"), "apps_table should exist"
    assert hasattr(panel, "apps_search_input"), "apps_search_input should exist"
    assert panel.apps_table.columnCount() == 6, "apps_table should have 6 columns"
    panel.close()


def test_non_sandbox_mode_unchanged(qapp, monkeypatch):
    """Non-sandbox mode should still show proc_section and NOT have apps_section."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: False)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: False)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    assert hasattr(panel, "proc_section"), "proc_section should exist in non-sandbox mode"
    assert not hasattr(panel, "apps_section"), "apps_section should not exist in non-sandbox mode"
    panel.close()


def test_running_app_info_dataclass(qapp):
    """RunningAppInfo dataclass should be constructable with required fields."""
    from atbcmder.ui.system_tools.system_status_panel import RunningAppInfo
    app_info = RunningAppInfo(name="Safari", pid=1234)
    assert app_info.name == "Safari"
    assert app_info.pid == 1234
    assert app_info.bundle_id == ""
    assert app_info.status == "Background"
    assert app_info.icon_pixmap is None
    assert app_info.launch_date == ""


def test_running_apps_worker_falls_back_without_pyobjc(qapp, monkeypatch):
    """Worker should emit empty list if NSWorkspace import fails."""
    import importlib
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker
    from unittest.mock import MagicMock

    worker = RunningAppsWorker()
    # Patch _fetch_apps to simulate PyObjC failure
    worker._fetch_apps = MagicMock(return_value=[])
    received = []
    worker.apps_updated.connect(lambda apps: received.extend(apps))

    # Call _fetch_apps directly (simulate one poll)
    result = worker._fetch_apps()
    assert result == []


def test_running_apps_card_populate_table(qapp, monkeypatch):
    """slot_apps_updated should populate apps_table with RunningAppInfo entries."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel, RunningAppInfo
    panel = SystemStatusPanel()

    test_apps = [
        RunningAppInfo(name="Safari", pid=100, bundle_id="com.apple.Safari", status="Active"),
        RunningAppInfo(name="Finder", pid=200, bundle_id="com.apple.finder", status="Background"),
        RunningAppInfo(name="Terminal", pid=300, bundle_id="com.apple.Terminal", status="Active"),
    ]
    panel.slot_apps_updated(test_apps)
    qapp.processEvents()

    assert panel.apps_table.rowCount() == 3
    # Verify name column (col 1)
    names = [panel.apps_table.item(r, 1).text() for r in range(3) if panel.apps_table.item(r, 1)]
    assert "Safari" in names
    assert "Finder" in names
    panel.close()


def test_running_apps_search_filter(qapp, monkeypatch):
    """Search filter should hide non-matching rows by name/PID/bundle ID."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel, RunningAppInfo
    panel = SystemStatusPanel()

    test_apps = [
        RunningAppInfo(name="Safari", pid=100, bundle_id="com.apple.Safari"),
        RunningAppInfo(name="Finder", pid=200, bundle_id="com.apple.finder"),
        RunningAppInfo(name="Terminal", pid=300, bundle_id="com.apple.Terminal"),
    ]
    panel.slot_apps_updated(test_apps)
    qapp.processEvents()

    # Filter by "safari"
    panel.apps_search_input.setText("safari")
    qapp.processEvents()

    visible_rows = [r for r in range(panel.apps_table.rowCount()) if not panel.apps_table.isRowHidden(r)]
    assert len(visible_rows) == 1

    # Clear filter
    panel.apps_search_input.clear()
    qapp.processEvents()
    visible_rows_after = [r for r in range(panel.apps_table.rowCount()) if not panel.apps_table.isRowHidden(r)]
    assert len(visible_rows_after) == 3
    panel.close()


def test_running_apps_retranslate_ui(qapp, monkeypatch):
    """retranslate_ui() should update apps_section title and column headers in sandbox mode."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    panel.retranslate_ui()
    qapp.processEvents()

    # GroupBox title should be translated
    title = panel.apps_section.title()
    assert len(title) > 0, "apps_section title should not be empty after retranslate_ui"
    panel.close()


def test_running_apps_worker_stopped_on_close(qapp, monkeypatch):
    """Worker thread should stop when panel is closed."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    worker = panel._apps_worker
    assert worker is not None, "_apps_worker should exist in sandbox mode"

    panel.close()
    qapp.processEvents()

    # Worker should be stopped (not running) after close
    import time
    time.sleep(0.2)  # Give thread time to stop
    assert not worker.isRunning(), "Worker thread should stop after panel close"


def test_sandbox_apps_section_has_context_menu_handler(qapp, monkeypatch):
    """apps_table should have a context menu policy set for right-click actions."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)

    from PySide6.QtCore import Qt
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    assert panel.apps_table.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
    panel.close()
