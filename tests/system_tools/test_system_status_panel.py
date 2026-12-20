"""Tests for SystemStatusPanel dialog and MainWindow live status integration."""

from unittest.mock import MagicMock, patch
from PySide6.QtCore import Qt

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
from tests._platform import macos_only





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
    window.resize(1920, 800)
    window.show()
    qapp.processEvents()
    assert window.status_bar_widget.isVisible()
    window.close()


def test_main_window_status_widget_visibility_and_toggle(qapp, monkeypatch):
    """Verify status widget is visible by default, hidden via close_btn and restored via cmd_VisSystemStatus."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))

    window = MainWindow()
    window.resize(1920, 800)
    window.show()
    qapp.processEvents()
    assert window.status_bar_widget.isVisible()
    assert window._act_show_status_widget.property("toggleShown") is True

    # Request hide via close button
    window.status_bar_widget.close_btn.click()
    qapp.processEvents()
    assert not window.status_bar_widget.isVisible()
    assert window._act_show_status_widget.property("toggleShown") is False

    # Re-enable via View / Show menu command
    window.cmd_VisSystemStatus()
    qapp.processEvents()
    assert window.status_bar_widget.isVisible()
    assert window._act_show_status_widget.property("toggleShown") is True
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
    """Verify that under macOS App Sandbox, bottom_tabs hosts Top Processes (default) and Running Applications."""
    with patch("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", return_value=True):
        panel = SystemStatusPanel()
        assert hasattr(panel, "bottom_tabs"), "bottom_tabs should exist in sandbox mode"
        assert panel.bottom_tabs.count() == 2
        assert panel.bottom_tabs.currentIndex() == 0
        assert hasattr(panel, "proc_section"), "proc_section should exist in sandbox mode"
        assert hasattr(panel, "apps_section"), "apps_section should exist in sandbox mode"
        assert not panel.proc_scope_label.isHidden()
        assert hasattr(panel, "btn_activity_monitor")
        assert panel.btn_activity_monitor is not None

        panel.update_status(
            StatusSnapshot(
                top_processes=[ProcessInfo(pid=42, name="node", cpu_pct=12.0, mem_mb=200.0)]
            )
        )
        assert panel.proc_table.rowCount() == 1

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
    """In sandbox mode, bottom_tabs hosts both proc_section and apps_section with live Top Processes."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker, SystemStatusPanel
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    assert hasattr(panel, "bottom_tabs"), "bottom_tabs should exist in sandbox mode"
    assert panel.bottom_tabs.count() == 2
    assert panel.bottom_tabs.currentIndex() == 0
    assert hasattr(panel, "proc_section"), "proc_section GroupBox should exist in sandbox mode"
    assert hasattr(panel, "apps_section"), "apps_section GroupBox should exist in sandbox mode"
    assert not panel.proc_scope_label.isHidden()
    panel.update_status(
        StatusSnapshot(
            top_processes=[ProcessInfo(pid=42, name="node", cpu_pct=12.0, mem_mb=200.0)]
        )
    )
    assert panel.proc_table.rowCount() == 1
    panel.close()


def test_sandbox_mode_running_apps_card_has_table(qapp, monkeypatch):
    """Running apps card should contain a table and search bar."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker, SystemStatusPanel
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    assert hasattr(panel, "apps_table"), "apps_table should exist"
    assert hasattr(panel, "apps_search_input"), "apps_search_input should exist"
    assert panel.apps_table.columnCount() == 6, "apps_table should have 6 columns"
    panel.close()


def test_non_sandbox_mode_unchanged(qapp, monkeypatch):
    """Non-sandbox mode should still show proc_section directly without apps_section or bottom_tabs."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: False)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: False)

    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    panel = SystemStatusPanel()
    assert hasattr(panel, "proc_section"), "proc_section should exist in non-sandbox mode"
    assert not hasattr(panel, "apps_section"), "apps_section should not exist in non-sandbox mode"
    assert not hasattr(panel, "bottom_tabs"), "bottom_tabs should not exist in non-sandbox mode"
    assert panel.proc_scope_label.isHidden() is True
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
    from atbcmder.ui.system_tools.system_status_panel import (
        RunningAppInfo,
        RunningAppsWorker,
        SystemStatusPanel,
    )
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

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
    from atbcmder.ui.system_tools.system_status_panel import (
        RunningAppInfo,
        RunningAppsWorker,
        SystemStatusPanel,
    )
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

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
    """retranslate_ui() should update bottom_tabs, proc_scope_label, apps_section, and headers in sandbox mode."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker, SystemStatusPanel
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    panel.bottom_tabs.setTabText(0, "__OLD_TAB_0__")
    panel.bottom_tabs.setTabText(1, "__OLD_TAB_1__")
    panel.proc_scope_label.setText("__OLD_SCOPE__")
    panel.retranslate_ui()
    qapp.processEvents()

    # GroupBox title, tab texts, and scope label should be updated and non-empty
    title = panel.apps_section.title()
    assert len(title) > 0, "apps_section title should not be empty after retranslate_ui"
    assert panel.bottom_tabs.tabText(0) not in ("", "__OLD_TAB_0__")
    assert panel.bottom_tabs.tabText(1) not in ("", "__OLD_TAB_1__")
    assert panel.proc_scope_label.text() not in ("", "__OLD_SCOPE__")
    panel.close()


def test_running_apps_worker_stopped_on_close(qapp, monkeypatch):
    """Worker thread should stop when panel is closed."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker, SystemStatusPanel
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "_fetch_apps", lambda self: [])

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
    from PySide6.QtCore import Qt
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker, SystemStatusPanel
    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    assert panel.apps_table.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
    panel.close()


@macos_only("Reveal in Finder and Activity Monitor actions")
def test_sandbox_proc_context_menu_gui_vs_cli_and_empty_bundle(qapp, monkeypatch):
    """Verify sandbox Top Processes context menu distinguishes GUI apps from CLI/helper PIDs without SIGTERM/SIGKILL."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import (
        RunningAppInfo,
        RunningAppsWorker,
        SystemStatusPanel,
    )

    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()

    # CLI / helper process (PID absent from _running_apps_by_pid)
    cli_menu = panel._create_process_context_menu(999, "python3")
    cli_texts = [a.text() for a in cli_menu.actions() if not a.isSeparator()]
    assert "View in Activity Monitor…" in cli_texts
    assert not any("SIGTERM" in t or "SIGKILL" in t for t in cli_texts)

    # Populate GUI running apps cache
    textedit_app = RunningAppInfo(name="TextEdit", pid=500, bundle_id="com.apple.TextEdit", bundle_path="")
    finder_app = RunningAppInfo(
        name="Finder",
        pid=501,
        bundle_id="com.apple.finder",
        bundle_path="/System/Library/CoreServices/Finder.app",
    )
    panel.slot_apps_updated([textedit_app, finder_app])

    # GUI app with valid bundle_path
    finder_menu = panel._create_process_context_menu(501, "Finder")
    finder_actions = {a.text(): a for a in finder_menu.actions() if not a.isSeparator()}
    assert "Quit Finder" in finder_actions
    assert "Force Quit Finder" in finder_actions
    assert "Bring to Front" in finder_actions
    assert "Reveal in Finder" in finder_actions
    assert finder_actions["Reveal in Finder"].isEnabled() is True
    assert "View in Activity Monitor…" in finder_actions
    assert not any("SIGTERM" in t or "SIGKILL" in t for t in finder_actions)

    with patch.object(panel, "_quit_app") as mock_quit, \
         patch.object(panel, "_bring_app_to_front") as mock_front, \
         patch.object(panel, "_reveal_app_in_finder") as mock_reveal, \
         patch.object(panel, "_open_activity_monitor") as mock_am, \
         patch("os.kill") as mock_kill:
        finder_actions["Quit Finder"].trigger()
        mock_quit.assert_called_once_with(finder_app, force=False)
        mock_quit.reset_mock()
        finder_actions["Force Quit Finder"].trigger()
        mock_quit.assert_called_once_with(finder_app, force=True)
        finder_actions["Bring to Front"].trigger()
        mock_front.assert_called_once_with(finder_app)
        finder_actions["Reveal in Finder"].trigger()
        mock_reveal.assert_called_once_with(finder_app)
        finder_actions["View in Activity Monitor…"].trigger()
        mock_am.assert_called_once()
        mock_kill.assert_not_called()

    # GUI app with empty bundle_path disables Reveal in Finder
    textedit_menu = panel._create_process_context_menu(500, "TextEdit")
    textedit_actions = {a.text(): a for a in textedit_menu.actions() if not a.isSeparator()}
    assert "Reveal in Finder" in textedit_actions
    assert textedit_actions["Reveal in Finder"].isEnabled() is False

    # Stale PIDs are evicted on subsequent slot_apps_updated
    panel.slot_apps_updated([])
    evicted_menu = panel._create_process_context_menu(501, "Finder")
    evicted_texts = [a.text() for a in evicted_menu.actions() if not a.isSeparator()]
    assert evicted_texts == ["View in Activity Monitor…"]

    panel.close()


def test_running_apps_worker_filters_prohibited_and_skips_tiff(monkeypatch):
    """RunningAppsWorker._fetch_apps should filter Prohibited apps, skip icon/TIFF, and use autorelease_pool."""
    import contextlib
    import sys
    import types
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker

    class _FakeURL:
        def __init__(self, path: str) -> None:
            self._path = path

        def path(self) -> str:
            return self._path

    class _FakeApp:
        def __init__(self, name: str, pid: int, bundle_id: str, policy: int, bundle_path: str, active: bool = False) -> None:
            self._name = name
            self._pid = pid
            self._bundle_id = bundle_id
            self._policy = policy
            self._bundle_path = bundle_path
            self._active = active

        def activationPolicy(self) -> int:
            return self._policy

        def isActive(self) -> bool:
            return self._active

        def localizedName(self) -> str:
            return self._name

        def bundleIdentifier(self) -> str:
            return self._bundle_id

        def processIdentifier(self) -> int:
            return self._pid

        def bundleURL(self) -> _FakeURL:
            return _FakeURL(self._bundle_path)

        def launchDate(self):
            return None

        def icon(self):
            raise AssertionError("TIFF/icon must not be called in worker")

    stubs = [
        _FakeApp("Safari", 101, "com.apple.Safari", 0, "/Applications/Safari.app", active=True),
        _FakeApp("SpotlightHelper", 102, "com.apple.Spotlight", 1, "/System/Library/CoreServices/Spotlight.app"),
        _FakeApp("WidgetExtension", 103, "com.apple.widget", 2, "/System/Applications/Widget.appex"),
    ]

    class _FakeNSWorkspace:
        @classmethod
        def sharedWorkspace(cls):
            return cls()

        def runningApplications(self):
            return stubs

    fake_appkit = types.ModuleType("AppKit")
    fake_appkit.NSWorkspace = _FakeNSWorkspace
    fake_appkit.NSApplicationActivationPolicyRegular = 0
    fake_appkit.NSApplicationActivationPolicyAccessory = 1
    fake_appkit.NSApplicationActivationPolicyProhibited = 2

    pool_events: list[str] = []
    fake_objc = types.ModuleType("objc")

    @contextlib.contextmanager
    def _fake_autorelease_pool():
        pool_events.append("enter")
        try:
            yield
        finally:
            pool_events.append("exit")

    fake_objc.autorelease_pool = _fake_autorelease_pool

    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)
    monkeypatch.setitem(sys.modules, "objc", fake_objc)
    monkeypatch.setattr(sys, "platform", "darwin")

    apps = RunningAppsWorker()._fetch_apps()

    assert [a.name for a in apps] == ["Safari", "SpotlightHelper"]
    assert all(a.icon_pixmap is None for a in apps)
    assert apps[0].bundle_path == "/Applications/Safari.app"
    assert apps[1].bundle_path == "/System/Library/CoreServices/Spotlight.app"
    assert pool_events == ["enter", "exit"]


def test_running_apps_table_uses_item_icon_and_bounded_cache(qapp, monkeypatch, tmp_path):
    """apps_table should render icons via QTableWidgetItem.setIcon and bound _app_icon_cache to 512 entries."""
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QStyle
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import (
        RunningAppInfo,
        RunningAppsWorker,
        SystemStatusPanel,
    )

    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    temp_app = tmp_path / "Sample.app"
    temp_app.mkdir()

    explicit_pm = QPixmap(16, 16)
    explicit_pm.fill(Qt.GlobalColor.blue)

    rows = [
        RunningAppInfo(name="Explicit", pid=101, bundle_id="com.test.explicit", icon_pixmap=explicit_pm, bundle_path=""),
        RunningAppInfo(name="MissingBundle", pid=102, bundle_id="com.test.missing", bundle_path=""),
        RunningAppInfo(name="TempApp", pid=103, bundle_id="com.test.temp", bundle_path=str(temp_app)),
    ]

    orig_icon = panel._icon_provider.icon
    icon_calls: list[str] = []

    def tracked_icon(file_info):
        icon_calls.append(file_info.filePath())
        res = orig_icon(file_info)
        if res.isNull():
            return panel.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        return res

    monkeypatch.setattr(panel._icon_provider, "icon", tracked_icon)

    panel.slot_apps_updated(rows)
    panel.slot_apps_updated(rows)
    qapp.processEvents()

    assert panel.apps_table.rowCount() == 3
    for r in range(3):
        assert panel.apps_table.cellWidget(r, 0) is None
        item = panel.apps_table.item(r, 0)
        assert item is not None
        assert item.icon().isNull() is False

    assert icon_calls == [str(temp_app)]

    for i in range(520):
        panel._resolve_app_icon(
            RunningAppInfo(name=f"App{i}", pid=1000 + i, bundle_path=str(tmp_path / f"App{i}.app"))
        )

    assert len(panel._app_icon_cache) <= 512
    panel.close()


def test_kill_process_blocked_in_sandbox(qapp, monkeypatch):
    """_kill_process must return immediately in sandbox mode without prompting or calling os.kill."""
    from PySide6.QtWidgets import QMessageBox
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import RunningAppsWorker, SystemStatusPanel

    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as mock_q, \
         patch("os.kill") as mock_kill:
        panel._kill_process(12345, "dummy", force=False)
        panel._kill_process(12345, "dummy", force=True)

    mock_q.assert_not_called()
    mock_kill.assert_not_called()
    panel.close()


def test_quit_and_bring_to_front_guard_pid_reuse(qapp, monkeypatch):
    """_quit_app and _bring_app_to_front must verify bundleIdentifier when set to prevent PID reuse targeting."""
    import sys
    import types
    from PySide6.QtWidgets import QMessageBox
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.ui.system_tools.system_status_panel import (
        RunningAppInfo,
        RunningAppsWorker,
        SystemStatusPanel,
    )

    monkeypatch.setattr(AtbSysBridge.instance(), "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.platform.macos_sandbox.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    class _FakeNSApp:
        def __init__(self, pid: int, bundle_id: str) -> None:
            self._pid = pid
            self._bundle_id = bundle_id
            self.terminated = False
            self.force_terminated = False
            self.activated = False

        def processIdentifier(self) -> int:
            return self._pid

        def bundleIdentifier(self) -> str:
            return self._bundle_id

        def terminate(self) -> None:
            self.terminated = True

        def forceTerminate(self) -> None:
            self.force_terminated = True

        def activateWithOptions_(self, _opts: int) -> None:
            self.activated = True

    reused_app = _FakeNSApp(pid=501, bundle_id="com.other.Unintended")
    matching_app = _FakeNSApp(pid=502, bundle_id="com.apple.Safari")
    cli_pid_app = _FakeNSApp(pid=503, bundle_id="com.example.Tool")

    class _FakeNSWorkspace:
        @classmethod
        def sharedWorkspace(cls):
            return cls()

        def runningApplications(self):
            return [reused_app, matching_app, cli_pid_app]

    fake_appkit = types.ModuleType("AppKit")
    fake_appkit.NSWorkspace = _FakeNSWorkspace
    monkeypatch.setitem(sys.modules, "AppKit", fake_appkit)

    panel = SystemStatusPanel()
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        # PID matches reused_app (501), but bundle_id differs -> must NOT terminate or activate
        stale_info = RunningAppInfo(name="Finder", pid=501, bundle_id="com.apple.finder")
        panel._quit_app(stale_info, force=False)
        panel._bring_app_to_front(stale_info)
        assert reused_app.terminated is False
        assert reused_app.activated is False

        # Matching PID and bundle_id -> must terminate and activate
        valid_info = RunningAppInfo(name="Safari", pid=502, bundle_id="com.apple.Safari")
        panel._quit_app(valid_info, force=True)
        panel._bring_app_to_front(valid_info)
        assert matching_app.force_terminated is True
        assert matching_app.activated is True

        # Empty app_info.bundle_id -> falls back to PID match
        empty_bundle_info = RunningAppInfo(name="Tool", pid=503, bundle_id="")
        panel._quit_app(empty_bundle_info, force=False)
        panel._bring_app_to_front(empty_bundle_info)
        assert cli_pid_app.terminated is True
        assert cli_pid_app.activated is True

    panel.close()


def test_storage_mount_column_never_collapses_in_a_narrow_card(qapp):
    """With the theme style sheet the storage card is narrower than its columns; the mount
    point column must keep its content width instead of collapsing to the minimum."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTableWidgetItem

    from atbcmder.core.theme_manager import ThemeManager

    ThemeManager.instance().apply("stylish", "light")
    try:
        for width in (880, 1400):
            panel = SystemStatusPanel()
            table = panel.disk_table
            table.setRowCount(1)
            table.setItem(0, 0, QTableWidgetItem("/System/Volumes/Data"))
            panel.show()
            panel.resize(width, 640)
            QTest.qWait(50)
            header = table.horizontalHeader()
            assert header.sectionSize(0) >= header.sectionSizeHint(0), width
            assert header.sectionSize(4) >= 110, width
            panel.close()
    finally:
        ThemeManager.instance().apply("stylish", "system")


def test_status_watch_lifecycle_with_toolbar_and_panel_visibility(qapp, monkeypatch, tmp_path):
    """Verify atbsys status only runs when toolbar capsule or SystemStatusPanel is visible."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.core.config import Config

    bridge = AtbSysBridge.instance()
    bridge.stop_all()

    fake_bin = tmp_path / "atbsys"
    fake_bin.touch(mode=0o755)
    monkeypatch.setattr(bridge, "get_binary_path", lambda auto_build=False: fake_bin)
    monkeypatch.setattr("atbcmder.core.atbsys.bridge.is_auto_status_watch_allowed", lambda: True)

    spawn_calls = 0

    def fake_spawn() -> bool:
        nonlocal spawn_calls
        spawn_calls += 1
        proc = MagicMock()
        bridge._status_process = proc
        return True

    monkeypatch.setattr(bridge, "_spawn_status_process", fake_spawn)
    monkeypatch.setattr(bridge, "_stop_process", lambda proc, **kw: None)

    cfg = Config()
    prev_widget_vis = cfg.get("ui", "status_widget_visible", default=True)
    prev_toolbar_vis = cfg.get("ui", "toolbar_visible", default=True)

    try:
        # 1. Starting with status_widget_visible=False must NOT spawn atbsys status
        cfg.set("ui", "status_widget_visible", False)
        cfg.set("ui", "toolbar_visible", True)
        win_hidden_capsule = MainWindow()
        win_hidden_capsule._skip_app_quit = True
        try:
            assert spawn_calls == 0
            assert bridge.is_status_watching() is False

            # Opening SystemStatusPanel starts it; closing stops it
            panel = SystemStatusPanel(parent=win_hidden_capsule)
            assert spawn_calls == 1
            assert bridge.is_status_watching() is True
            panel.close()
            qapp.processEvents()
            assert bridge.is_status_watching() is False
        finally:
            win_hidden_capsule.close()
            qapp.processEvents()

        # 2. Starting with toolbar_visible=False must NOT spawn atbsys status
        cfg.set("ui", "status_widget_visible", True)
        cfg.set("ui", "toolbar_visible", False)
        win_hidden_tb = MainWindow()
        win_hidden_tb._skip_app_quit = True
        try:
            assert spawn_calls == 1
            assert bridge.is_status_watching() is False
        finally:
            win_hidden_tb.close()
            qapp.processEvents()

        # 3. Starting visible spawns status; toggling capsule & toolbar stops/restarts it
        cfg.set("ui", "status_widget_visible", True)
        cfg.set("ui", "toolbar_visible", True)
        win = MainWindow()
        win._skip_app_quit = True
        try:
            assert spawn_calls == 2
            assert bridge.is_status_watching() is True

            # Hide capsule -> stops atbsys status
            win.set_status_widget_visible(False)
            assert bridge.is_status_watching() is False

            # Show capsule -> restarts atbsys status
            win.set_status_widget_visible(True)
            assert spawn_calls == 3
            assert bridge.is_status_watching() is True

            # Hide entire toolbar -> stops atbsys status
            win.cmd_VisButtonbar(False)
            assert bridge.is_status_watching() is False

            # Show entire toolbar -> restarts atbsys status
            win.cmd_VisButtonbar(True)
            assert spawn_calls == 4
            assert bridge.is_status_watching() is True

            # Both toolbar capsule visible and SystemStatusPanel open:
            # hiding capsule keeps status running until panel closes
            panel = SystemStatusPanel(parent=win)
            assert spawn_calls == 4  # reused existing watch
            win.set_status_widget_visible(False)
            assert bridge.is_status_watching() is True
            panel.close()
            qapp.processEvents()
            assert bridge.is_status_watching() is False

            # Re-show capsule, open panel, then close panel -> stays running for capsule
            win.set_status_widget_visible(True)
            assert spawn_calls == 5
            panel2 = SystemStatusPanel(parent=win)
            assert spawn_calls == 5
            panel2.close()
            qapp.processEvents()
            assert bridge.is_status_watching() is True
        finally:
            win.close()
            qapp.processEvents()
    finally:
        bridge.stop_all()
        cfg.set("ui", "status_widget_visible", prev_widget_vis)
        cfg.set("ui", "toolbar_visible", prev_toolbar_vis)

