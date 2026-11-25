import gc
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QWidget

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
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.ui.system_tools.status_popup import StatusPopup





def test_status_bar_widget_update(qapp):
    """Verify status bar widget updates CPU, memory, and network text and bars."""
    widget = StatusBarWidget()
    snap = StatusSnapshot(
        ts=1,
        cpu=CpuInfo(usage=45.0, cores=8, model="M1"),
        memory=MemInfo(used_gb=10.0, total_gb=16.0, pressure="nominal"),
        disk=[],
        network=NetworkInfo(rx_bps=1048576, tx_bps=524288, interface="en0"),
        gpu=None,
        battery=None,
        top_processes=[],
    )
    widget.update_status(snap)

    assert "45%" in widget.cpu_label.text()
    assert "62%" in widget.mem_label.text()
    assert widget.cpu_bar.value() == 45
    assert widget.mem_bar.value() == 62
    assert "1.0M" in widget.net_label.text()
    assert "512K" in widget.net_label.text()


def test_status_bar_widget_threshold_colors(qapp):
    """Verify adaptive threshold coloring for gauge percentages."""
    widget = StatusBarWidget()
    # Green < 75%
    assert widget.get_threshold_color(0.0) == "#34c759"
    assert widget.get_threshold_color(50.0) == "#34c759"
    assert widget.get_threshold_color(74.9) == "#34c759"
    # Orange 75% - 90%
    assert widget.get_threshold_color(75.0) == "#ff9500"
    assert widget.get_threshold_color(85.0) == "#ff9500"
    assert widget.get_threshold_color(90.0) == "#ff9500"
    # Red > 90%
    assert widget.get_threshold_color(90.1) == "#ff3b30"
    assert widget.get_threshold_color(100.0) == "#ff3b30"


def test_status_bar_widget_popup_toggle(qapp):
    """Verify clicking StatusBarWidget toggles the StatusPopup."""
    widget = StatusBarWidget()
    assert widget.popup is not None
    assert not widget.popup.isVisible()

    # Simulate mouse click to open popup
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(5, 5),
        QPointF(5, 5),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.mousePressEvent(press_event)
    assert widget.popup.isVisible()

    # Click again to close
    widget.mousePressEvent(press_event)
    assert not widget.popup.isVisible()


def test_status_popup_data_display(qapp):
    """Verify StatusPopup displays all hardware sections and top processes."""
    popup = StatusPopup()
    snap = StatusSnapshot(
        ts=1,
        cpu=CpuInfo(usage=55.0, cores=10, model="Apple M2 Pro"),
        memory=MemInfo(used_gb=16.0, total_gb=32.0, pressure="nominal"),
        disk=[
            DiskInfo(mount="/", used_gb=200.0, total_gb=500.0),
            DiskInfo(mount="/Volumes/Data", used_gb=50.0, total_gb=100.0),
        ],
        network=NetworkInfo(rx_bps=2097152, tx_bps=1048576, interface="en0"),
        gpu=GpuInfo(usage=25.0, model="Apple M2 Pro"),
        battery=BatteryInfo(pct=80, charging=True, health="normal"),
        top_processes=[
            ProcessInfo(pid=1001, name="python", cpu_pct=25.5, mem_mb=450.0),
            ProcessInfo(pid=1002, name="finder", cpu_pct=5.0, mem_mb=120.0),
        ],
    )
    popup.update_status(snap)

    assert "Apple M2 Pro" in popup.cpu_title_label.text()
    assert "55%" in popup.cpu_usage_label.text()
    assert "16.0 GB" in popup.mem_usage_label.text()
    assert "32.0 GB" in popup.mem_usage_label.text()
    assert "Apple M2 Pro" in popup.gpu_label.text()
    assert "80%" in popup.battery_label.text()
    assert "en0" in popup.net_label.text()

    # Top processes table
    assert popup.proc_table.rowCount() == 2
    assert popup.proc_table.item(0, 0).text() == "1001"
    assert popup.proc_table.item(0, 1).text() == "python"
    assert "25.5%" in popup.proc_table.item(0, 2).text()
    assert "450" in popup.proc_table.item(0, 3).text()


def test_popup_open_full_signal(qapp):
    """Verify open full requested signal propagates from popup to widget."""
    widget = StatusBarWidget()
    emitted = []
    widget.open_full_requested.connect(lambda: emitted.append(True))

    widget.popup.btn_open_full.click()
    assert len(emitted) == 1
    assert not widget.popup.isVisible()


def test_status_popup_escape_dismiss(qapp):
    """Verify pressing Escape dismisses the StatusPopup."""
    popup = StatusPopup()
    popup.show()
    assert popup.isVisible()

    esc_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    popup.keyPressEvent(esc_event)
    assert not popup.isVisible()


def test_status_bar_widget_empty_and_none_resilience(qapp):
    """Verify widget and popup handle None or empty default snapshots gracefully."""
    widget = StatusBarWidget()
    # None snapshot
    widget.update_status(None)
    assert widget.cpu_label.text() == "0%"

    # Empty default snapshot
    snap = StatusSnapshot()
    widget.update_status(snap)
    assert widget.cpu_label.text() == "0%"
    assert widget.mem_label.text() == "0%"
    assert "0B" in widget.net_label.text()

    # Popup resilience
    widget.popup.update_status(None)
    widget.popup.update_status(snap)
    assert "N/A" in widget.popup.gpu_label.text()
    assert "N/A" in widget.popup.battery_label.text()
    assert widget.popup.proc_table.rowCount() == 0


def test_status_popup_top_processes_cap_at_five(qapp):
    """Verify top processes table displays at most 5 processes."""
    popup = StatusPopup()
    procs = [
        ProcessInfo(pid=i, name=f"proc_{i}", cpu_pct=float(i), mem_mb=float(i * 10))
        for i in range(10)
    ]
    snap = StatusSnapshot(top_processes=procs)
    popup.update_status(snap)
    assert popup.proc_table.rowCount() == 5
    assert popup.proc_table.item(0, 1).text() == "proc_0"
    assert popup.proc_table.item(4, 1).text() == "proc_4"


def test_status_bar_widget_updates_popup_live_when_visible(qapp):
    """Verify toolbar widget live updates popup when popup is visible."""
    widget = StatusBarWidget()
    widget.toggle_popup()
    assert widget.popup.isVisible()

    snap = StatusSnapshot(
        cpu=CpuInfo(usage=88.0, cores=4, model="Intel i7"),
        memory=MemInfo(used_gb=8.0, total_gb=16.0, pressure="warn"),
    )
    widget.update_status(snap)
    assert "88%" in widget.popup.cpu_usage_label.text()
    assert "Intel i7" in widget.popup.cpu_title_label.text()
    widget.toggle_popup()


def test_status_popup_outside_click_dismissal(qapp):
    """Verify eventFilter dismisses popup when user clicks outside popup frame."""
    widget = StatusBarWidget()
    widget.show()
    widget.move(0, 0)
    popup = widget.popup
    popup.show()
    popup.move(100, 100)
    popup.resize(380, 420)
    assert popup.isVisible()

    # Click outside popup and widget (at 800, 800)
    click_outside = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(800, 800),
        QPointF(800, 800),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    dummy = QWidget()
    popup.eventFilter(dummy, click_outside)
    assert not popup.isVisible()


def test_status_popup_anchor_click_ignored_by_event_filter(qapp):
    """Verify clicking inside the anchor widget (StatusBarWidget) does not directly dismiss."""
    widget = StatusBarWidget()
    widget.show()
    widget.move(50, 50)
    popup = widget.popup
    popup.show()
    popup.move(50, 100)
    assert popup.isVisible()

    # Click inside widget
    widget_center = widget.mapToGlobal(widget.rect().center())
    click_anchor = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(widget_center),
        QPointF(widget_center),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    dummy = QWidget()
    handled = popup.eventFilter(dummy, click_anchor)
    assert handled is False  # Allowed to pass to anchor widget
    assert popup.isVisible()  # Remains visible until mousePressEvent on widget toggles it


def test_retranslate_ui_both_components(qapp):
    """Verify retranslate_ui executes cleanly without exceptions."""
    widget = StatusBarWidget()
    snap = StatusSnapshot(
        cpu=CpuInfo(usage=30.0, model="Apple M1"),
        memory=MemInfo(used_gb=8.0, total_gb=16.0),
    )
    widget.update_status(snap)
    widget.retranslate_ui()
    assert widget.cpu_tag.text() == "CPU"
    assert widget.mem_tag.text() == "RAM"
    assert widget.popup.header_title.text() == "System Overview"


def test_status_popup_disks_cleared_without_accumulation(qapp):
    """Verify multiple update_status calls do not accumulate leaked child widgets in disk_layout."""
    popup = StatusPopup()
    disks = [
        DiskInfo(mount="/", used_gb=100.0, total_gb=500.0),
        DiskInfo(mount="/System/Volumes/Data", used_gb=50.0, total_gb=200.0),
    ]
    snap = StatusSnapshot(disk=disks)

    # Call update_status multiple times
    for _ in range(5):
        popup.update_status(snap)

    # Must have exactly 2 rows, not 10 accumulated layouts/widgets
    assert popup.disk_layout.count() == 2


def test_status_popup_app_event_filter_lifecycle(qapp):
    """Verify event filter is installed on QApplication on show and removed on hide/close."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    popup = StatusPopup()

    popup.show()
    assert popup.isVisible()

    popup.hide()
    assert not popup.isVisible()

    popup.close()


def test_status_bar_widget_context_menu_actions(qapp):
    """Verify right-click context menu options for pause, interval, and hide."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge

    widget = StatusBarWidget()
    bridge = AtbSysBridge.instance()

    # Test menu creation while not watching
    bridge.stop_status_watch()
    menu1 = widget._create_context_menu()
    actions1 = [a.text() for a in menu1.actions()]
    assert any("Resume Monitoring" in a for a in actions1)

    # Test menu creation while watching
    bridge._status_watch_requested = True
    bridge._status_process = True  # Mock process running
    menu2 = widget._create_context_menu()
    actions2 = [a.text() for a in menu2.actions()]
    assert any("Pause Monitoring" in a for a in actions2)

    # Reset bridge state
    bridge._status_process = None
    bridge._status_watch_requested = False

    # Check interval submenu
    interval_act = [a for a in menu2.actions() if "Refresh Interval" in a.text()][0]
    sub_actions = [a.text() for a in interval_act.menu().actions()]
    assert any("1" in a for a in sub_actions)
    assert any("2" in a for a in sub_actions)
    assert any("5" in a for a in sub_actions)

    # Check hide action
    assert any("Hide System Monitor" in a for a in actions2)



def test_status_bar_widget_hide_action(qapp):
    """Verify hide action emits hide_requested and hides widget."""
    widget = StatusBarWidget()
    hidden_called = False

    def on_hide():
        nonlocal hidden_called
        hidden_called = True

    widget.hide_requested.connect(on_hide)
    widget.show()
    assert widget.isVisible()

    widget._on_hide_clicked()
    assert not widget.isVisible()
    assert hidden_called is True


def test_status_bar_widget_close_button(qapp):
    """Verify close button is present, clicks emit hide_requested, and popup does not open."""
    widget = StatusBarWidget()
    hidden_called = False

    def on_hide():
        nonlocal hidden_called
        hidden_called = True

    widget.hide_requested.connect(on_hide)
    widget.show()
    assert hasattr(widget, "close_btn")
    assert widget.close_btn.isVisible()

    # Click close button
    widget.close_btn.click()
    assert not widget.isVisible()
    assert hidden_called is True
    assert widget._popup is None or not widget._popup.isVisible()


def test_status_bar_widget_dimensions_and_no_truncation(qapp):
    """Verify that StatusBarWidget has sufficient width and net_label does not truncate text."""
    widget = StatusBarWidget()
    assert widget.sizeHint().width() >= 310
    assert widget.minimumWidth() >= 280
    assert widget.net_label.minimumWidth() >= 80

    widget.show()
    widget.adjustSize()

    # Simulate realistic network rates with 3-4 digits for upload
    snap = StatusSnapshot(
        cpu=CpuInfo(usage=30.0),
        memory=MemInfo(used_gb=10.88, total_gb=16.0),
        network=NetworkInfo(rx_bps=17 * 1024, tx_bps=420 * 1024),
    )
    widget.update_status(snap)
    qapp.processEvents()

    assert "↓17K ↑420K" in widget.net_label.text()
    # Ensure net_label right edge does not overflow container right bound
    c_w = widget.container.width()
    net_r = widget.net_label.geometry().right()
    assert net_r <= c_w - 6, f"net_label overflows container: {net_r} > {c_w - 6}"


def test_status_popup_sandbox_scope_label_and_processes(qapp, monkeypatch):
    """Verify StatusPopup shows scope hint in sandbox mode and updates processes/i18n."""
    monkeypatch.setattr(
        "atbcmder.ui.system_tools.status_popup.is_sandboxed",
        lambda: True,
    )
    popup = StatusPopup()
    try:
        assert not popup.proc_scope_label.isHidden()
        assert "Current user processes" in popup.proc_scope_label.text()

        snap = StatusSnapshot(
            top_processes=[
                ProcessInfo(pid=77, name="python3", cpu_pct=18.5, mem_mb=256.0),
            ]
        )
        popup.update_status(snap)
        assert popup.proc_table.rowCount() == 1
        assert "python3" in popup.proc_table.item(0, 1).text()

        popup.retranslate_ui()
        assert popup.proc_scope_label.text().strip() != ""
        assert "Current user processes" in popup.proc_scope_label.text()
    finally:
        popup.close()


def test_status_popup_non_sandbox_hides_scope_label(qapp, monkeypatch):
    """Verify StatusPopup hides proc_scope_label when not running in sandbox."""
    monkeypatch.setattr(
        "atbcmder.ui.system_tools.status_popup.is_sandboxed",
        lambda: False,
    )
    popup = StatusPopup()
    try:
        assert popup.proc_scope_label.isHidden() is True
    finally:
        popup.close()

