"""Tests for HUD system monitoring bounded ring buffer and memory allocation optimizations."""

from collections import deque
import pytest
from PySide6.QtCore import Qt, QCoreApplication
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QSpacerItem, QSizePolicy, QProgressBar

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import StatusSnapshot, CpuInfo, MemInfo, DiskInfo, ProcessInfo, NetworkInfo
from atbcmder.utils.qt_utils import clear_layout


def test_atbsys_bridge_history_bounded_ring_buffer():
    """Verify AtbSysBridge maintains a deque(maxlen=120) of historical StatusSnapshot samples."""
    bridge = AtbSysBridge()
    assert hasattr(bridge, "_history")
    assert isinstance(bridge._history, deque)
    assert bridge._history.maxlen == 120

    # Inject 150 snapshot lines
    for i in range(150):
        fake_json = f'{{"cpu": {{"usage": {float(i % 100)}}}, "memory": {{"percent": 50.0}}}}'
        bridge._handle_status_line(fake_json)

    history = bridge.get_history()
    assert len(history) == 120
    # FIFO: First 30 items should have been dropped, latest is i=149
    assert history[-1].cpu.usage == float(149 % 100)
    assert history[0].cpu.usage == float(30 % 100)

    # Test clear_history
    bridge.clear_history()
    assert len(bridge.get_history()) == 0


def test_clear_layout_recursively_deletes_widgets_and_spacers(qapp):
    """Verify clear_layout safely removes and deletes widgets, spacers, and sub-layouts."""
    import shiboken6

    parent = QWidget()
    root_layout = QVBoxLayout(parent)

    lbl1 = QLabel("Label 1")
    root_layout.addWidget(lbl1)

    spacer = QSpacerItem(20, 40, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
    root_layout.addItem(spacer)

    sub_layout = QVBoxLayout()
    lbl2 = QLabel("Label 2")
    sub_layout.addWidget(lbl2)
    root_layout.addLayout(sub_layout)

    assert root_layout.count() == 3
    assert shiboken6.isValid(lbl1)
    assert shiboken6.isValid(lbl2)

    from PySide6.QtCore import QEvent
    clear_layout(root_layout)

    assert root_layout.count() == 0
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(lbl1)
    assert not shiboken6.isValid(lbl2)


def test_system_status_panel_history_ring_buffer(qapp):
    """Verify SystemStatusPanel maintains a 120-item ring buffer and pre-seeds from bridge."""
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel, MetricHistoryGraphWidget

    bridge = AtbSysBridge.instance()
    bridge.clear_history()

    # Pre-populate bridge with 10 snapshots
    for i in range(10):
        bridge._handle_status_line(f'{{"cpu": {{"usage": {float(i)}}}, "memory": {{"percent": 40.0}}}}')

    panel = SystemStatusPanel()
    assert hasattr(panel, "_history")
    assert isinstance(panel._history, deque)
    assert panel._history.maxlen == 120
    # Should pre-seed 10 snapshots from bridge
    assert len(panel._history) == 10

    assert hasattr(panel, "cpu_chart")
    assert hasattr(panel, "mem_chart")
    assert isinstance(panel.cpu_chart, MetricHistoryGraphWidget)
    assert isinstance(panel.mem_chart, MetricHistoryGraphWidget)
    assert panel.cpu_chart._history.maxlen == 120
    assert panel.mem_chart._history.maxlen == 120

    # Inject 140 more snapshots
    for i in range(140):
        snap = StatusSnapshot(cpu=CpuInfo(usage=float(i % 100)), memory=MemInfo(used_gb=8.0, total_gb=16.0))
        panel.update_status(snap)

    assert len(panel._history) == 120
    assert len(panel.cpu_chart._history) == 120
    assert len(panel.mem_chart._history) == 120
    panel.close()


def test_system_status_panel_inplace_process_and_disk_item_reuse(qapp):
    """Verify QTableWidgetItems and disk cell widgets are reused in-place across status ticks."""
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel

    panel = SystemStatusPanel()
    snap1 = StatusSnapshot(
        disk=[
            DiskInfo(mount="/", total_gb=500.0, used_gb=200.0),
            DiskInfo(mount="/data", total_gb=1000.0, used_gb=300.0),
        ],
        top_processes=[
            ProcessInfo(pid=101, name="finder", cpu_pct=5.0, mem_mb=250.0),
            ProcessInfo(pid=102, name="terminal", cpu_pct=2.0, mem_mb=120.0),
        ],
    )
    panel.update_status(snap1)

    # Record object IDs of row 0 items
    proc_item_pid_id = id(panel.proc_table.item(0, 0))
    proc_item_name_id = id(panel.proc_table.item(0, 1))
    disk_item_mount_id = id(panel.disk_table.item(0, 0))
    disk_cell_widget_id = id(panel.disk_table.cellWidget(0, 4))

    # Tick 2 with updated metrics for same processes and disks
    snap2 = StatusSnapshot(
        disk=[
            DiskInfo(mount="/", total_gb=500.0, used_gb=210.0),
            DiskInfo(mount="/data", total_gb=1000.0, used_gb=310.0),
        ],
        top_processes=[
            ProcessInfo(pid=101, name="finder", cpu_pct=8.0, mem_mb=260.0),
            ProcessInfo(pid=102, name="terminal", cpu_pct=3.0, mem_mb=125.0),
        ],
    )
    panel.update_status(snap2)

    # Identical Python and C++ objects must be preserved in-place
    assert id(panel.proc_table.item(0, 0)) == proc_item_pid_id
    assert id(panel.proc_table.item(0, 1)) == proc_item_name_id
    assert id(panel.disk_table.item(0, 0)) == disk_item_mount_id
    assert id(panel.disk_table.cellWidget(0, 4)) == disk_cell_widget_id

    # Content must reflect updated values
    assert panel.proc_table.item(0, 2).text() == "8.0%"
    assert panel.disk_table.item(0, 2).text() == "210.0 GB"
    panel.close()


def test_system_status_panel_style_bar_tier_caching(qapp):
    """Verify _style_progress_bar caches stylesheet and does not re-apply when tier is unchanged."""
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel

    panel = SystemStatusPanel()
    bar = QProgressBar()

    # Initial style application (value 10 -> Green tier)
    panel._style_progress_bar(bar, 10.0)
    assert bar.property("_last_tier_color") == "#34c759"

    # Mutate stylesheet attribute to sentinel string
    bar.setStyleSheet("SENTINEL_STYLE")

    # Update with 20.0 (still Green tier): should NOT re-apply stylesheet
    panel._style_progress_bar(bar, 20.0)
    assert bar.styleSheet() == "SENTINEL_STYLE"

    # Update with 80.0 (Orange tier): tier changed, should update stylesheet
    panel._style_progress_bar(bar, 80.0)
    assert bar.property("_last_tier_color") == "#ff9500"
    assert "SENTINEL_STYLE" not in bar.styleSheet()
    panel.close()


def test_status_popup_inplace_reuse_and_css_caching(qapp):
    """Verify StatusPopup reuses table items, disk widgets, and caches CSS stylesheets."""
    from atbcmder.ui.system_tools.status_popup import StatusPopup

    popup = StatusPopup()
    snap1 = StatusSnapshot(
        cpu=CpuInfo(usage=15.0),
        memory=MemInfo(used_gb=4.0, total_gb=16.0),
        disk=[
            DiskInfo(mount="/", total_gb=500.0, used_gb=200.0),
            DiskInfo(mount="/home", total_gb=1000.0, used_gb=400.0),
        ],
        top_processes=[
            ProcessInfo(pid=1, name="init", cpu_pct=1.0, mem_mb=10.0),
            ProcessInfo(pid=2, name="kthreadd", cpu_pct=0.5, mem_mb=20.0),
        ],
    )
    popup.update_status(snap1)

    # Initial check on CPU bar tier caching
    assert popup.cpu_bar.property("_last_tier_color") == "#34c759"
    popup.cpu_bar.setStyleSheet("SENTINEL_POPUP")

    proc_pid_id = id(popup.proc_table.item(0, 0))
    proc_name_id = id(popup.proc_table.item(0, 1))
    assert hasattr(popup, "_disk_rows") and len(popup._disk_rows) >= 2
    disk_lbl_id = id(popup._disk_rows[0]["lbl"])
    disk_bar_id = id(popup._disk_rows[0]["bar"])

    # Tick 2 with same tier for CPU and updated metrics
    snap2 = StatusSnapshot(
        cpu=CpuInfo(usage=25.0),
        memory=MemInfo(used_gb=6.0, total_gb=16.0),
        disk=[
            DiskInfo(mount="/", total_gb=500.0, used_gb=215.0),
            DiskInfo(mount="/home", total_gb=1000.0, used_gb=410.0),
        ],
        top_processes=[
            ProcessInfo(pid=1, name="init", cpu_pct=1.2, mem_mb=11.0),
            ProcessInfo(pid=2, name="kthreadd", cpu_pct=0.6, mem_mb=21.0),
        ],
    )
    popup.update_status(snap2)

    # In-place reuse assertions
    assert id(popup.proc_table.item(0, 0)) == proc_pid_id
    assert id(popup.proc_table.item(0, 1)) == proc_name_id
    assert id(popup._disk_rows[0]["lbl"]) == disk_lbl_id
    assert id(popup._disk_rows[0]["bar"]) == disk_bar_id
    assert "215.0 GB" in popup._disk_rows[0]["lbl"].text()
    assert popup.proc_table.item(0, 2).text() == "1.2%"

    # CPU bar remained in Green tier, stylesheet shouldn't have been re-applied
    assert popup.cpu_bar.styleSheet() == "SENTINEL_POPUP"

    # Tick 3 with Critical CPU tier (>90)
    snap3 = StatusSnapshot(
        cpu=CpuInfo(usage=95.0),
        memory=MemInfo(used_gb=6.0, total_gb=16.0),
    )
    popup.update_status(snap3)
    assert popup.cpu_bar.property("_last_tier_color") == "#ff3b30"
    assert "SENTINEL_POPUP" not in popup.cpu_bar.styleSheet()
    popup.close()


def test_status_bar_widget_style_caching(qapp):
    """Verify StatusBarWidget caches stylesheet and avoids redundant CSS updates."""
    from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget

    widget = StatusBarWidget()
    snap1 = StatusSnapshot(
        cpu=CpuInfo(usage=10.0),
        memory=MemInfo(used_gb=2.0, total_gb=16.0),
    )
    widget.update_status(snap1)
    assert widget.cpu_bar.property("_last_tier_color") == "#34c759"
    widget.cpu_bar.setStyleSheet("SENTINEL_STATUS_BAR")

    # Update with 20% (still green)
    snap2 = StatusSnapshot(
        cpu=CpuInfo(usage=20.0),
        memory=MemInfo(used_gb=3.0, total_gb=16.0),
    )
    widget.update_status(snap2)
    assert widget.cpu_bar.styleSheet() == "SENTINEL_STATUS_BAR"

    # Update with 80% (orange tier)
    snap3 = StatusSnapshot(
        cpu=CpuInfo(usage=80.0),
        memory=MemInfo(used_gb=3.0, total_gb=16.0),
    )
    widget.update_status(snap3)
    assert widget.cpu_bar.property("_last_tier_color") == "#ff9500"
    assert "SENTINEL_STATUS_BAR" not in widget.cpu_bar.styleSheet()
    widget.close()


def test_long_running_churn_zero_object_accumulation(qapp):
    """Simulate 200 consecutive monitoring ticks and verify bounded allocations and zero churn."""
    import gc
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel
    from atbcmder.ui.system_tools.status_popup import StatusPopup
    from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget

    bridge = AtbSysBridge.instance()
    bridge.clear_history()

    panel = SystemStatusPanel()
    popup = StatusPopup()
    status_bar = StatusBarWidget()

    # Warm up with 5 ticks to establish baseline widget allocations
    for i in range(5):
        snap = StatusSnapshot(
            cpu=CpuInfo(usage=float(10 + (i % 20)), cores=8, model="Apple M2"),
            memory=MemInfo(used_gb=8.0 + (i % 3), total_gb=16.0),
            disk=[
                DiskInfo(mount="/", total_gb=500.0, used_gb=200.0 + i),
                DiskInfo(mount="/System/Volumes/Data", total_gb=1000.0, used_gb=400.0 + i),
            ],
            top_processes=[
                ProcessInfo(pid=100 + p, name=f"proc_{p}", cpu_pct=float(p), mem_mb=float(p * 10))
                for p in range(5)
            ],
        )
        panel.update_status(snap)
        popup.update_status(snap)
        status_bar.update_status(snap)

    gc.collect()
    QCoreApplication.processEvents()

    # Snapshot baseline counts of active Qt widgets / items
    baseline_panel_table_items = [
        panel.proc_table.item(r, c)
        for r in range(panel.proc_table.rowCount())
        for c in range(panel.proc_table.columnCount())
    ]
    baseline_popup_table_items = [
        popup.proc_table.item(r, c)
        for r in range(popup.proc_table.rowCount())
        for c in range(popup.proc_table.columnCount())
    ]
    baseline_panel_disk_widgets = [
        panel.disk_table.cellWidget(r, 4)
        for r in range(panel.disk_table.rowCount())
    ]
    baseline_popup_disk_rows_count = len(popup._disk_rows)

    # Run 200 consecutive ticks simulating 200 seconds of runtime
    for i in range(200):
        snap = StatusSnapshot(
            cpu=CpuInfo(usage=float(5 + (i % 90)), cores=8, model="Apple M2"),
            memory=MemInfo(used_gb=8.0 + (i % 4), total_gb=16.0),
            disk=[
                DiskInfo(mount="/", total_gb=500.0, used_gb=200.0 + (i % 10)),
                DiskInfo(mount="/System/Volumes/Data", total_gb=1000.0, used_gb=400.0 + (i % 20)),
            ],
            top_processes=[
                ProcessInfo(pid=100 + p, name=f"proc_{p}", cpu_pct=float((p * 7 + i) % 100), mem_mb=float(p * 10 + i))
                for p in range(5)
            ],
        )
        panel.update_status(snap)
        popup.update_status(snap)
        status_bar.update_status(snap)

    gc.collect()
    QCoreApplication.processEvents()

    # Verify that panel history and charts are capped strictly at 120
    assert len(panel._history) == 120
    assert len(panel.cpu_chart._history) == 120
    assert len(panel.mem_chart._history) == 120

    # Verify that table item identities were 100% preserved in-place (ZERO new items allocated)
    current_panel_table_items = [
        panel.proc_table.item(r, c)
        for r in range(panel.proc_table.rowCount())
        for c in range(panel.proc_table.columnCount())
    ]
    assert [id(it) for it in current_panel_table_items] == [id(it) for it in baseline_panel_table_items]

    current_popup_table_items = [
        popup.proc_table.item(r, c)
        for r in range(popup.proc_table.rowCount())
        for c in range(popup.proc_table.columnCount())
    ]
    assert [id(it) for it in current_popup_table_items] == [id(it) for it in baseline_popup_table_items]

    current_panel_disk_widgets = [
        panel.disk_table.cellWidget(r, 4)
        for r in range(panel.disk_table.rowCount())
    ]
    assert [id(w) for w in current_panel_disk_widgets] == [id(w) for w in baseline_panel_disk_widgets]

    assert len(popup._disk_rows) == baseline_popup_disk_rows_count

    panel.close()
    popup.close()
    status_bar.close()


def test_system_status_panel_preserves_pid_selection_and_caches_pressure_css(qapp):
    """Verify selected process PID stays selected across re-sorted ticks and mem_pressure_label caches CSS."""
    from PySide6.QtCore import Qt
    from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel

    panel = SystemStatusPanel()
    snap1 = StatusSnapshot(
        memory=MemInfo(used_gb=4.0, total_gb=16.0, pressure="nominal"),
        top_processes=[
            ProcessInfo(pid=101, name="alpha", cpu_pct=50.0, mem_mb=100.0),
            ProcessInfo(pid=102, name="beta", cpu_pct=10.0, mem_mb=200.0),
        ],
    )
    panel.update_status(snap1)

    # Check mem_pressure_label tier caching
    assert panel.mem_pressure_label.property("_last_pressure_color") == "#34c759"
    panel.mem_pressure_label.setStyleSheet("SENTINEL_PRESSURE")

    # Sort by CPU % (col 2) descending so PID 101 is row 0, PID 102 is row 1
    panel.proc_table.sortItems(2, Qt.SortOrder.DescendingOrder)
    assert panel.proc_table.item(0, 0).text() == "101"

    # User selects row 0 (PID 101)
    panel.proc_table.selectRow(0)
    assert panel.proc_table.currentRow() == 0

    # Tick 2: PID 102 spikes to 80% CPU while PID 101 drops to 20% CPU (order flips!)
    snap2 = StatusSnapshot(
        memory=MemInfo(used_gb=5.0, total_gb=16.0, pressure="nominal"),
        top_processes=[
            ProcessInfo(pid=102, name="beta", cpu_pct=80.0, mem_mb=200.0),
            ProcessInfo(pid=101, name="alpha", cpu_pct=20.0, mem_mb=100.0),
        ],
    )
    panel.update_status(snap2)

    # Pressure remained nominal, so stylesheet must not have been re-applied
    assert panel.mem_pressure_label.styleSheet() == "SENTINEL_PRESSURE"

    # Selection must have followed PID 101 to its new sorted row (row 1)
    selected_row = panel.proc_table.currentRow()
    assert selected_row == 1
    assert panel.proc_table.item(selected_row, 0).text() == "101"

    # Tick 3: Memory pressure changes to critical -> stylesheet updates
    snap3 = StatusSnapshot(
        memory=MemInfo(used_gb=15.0, total_gb=16.0, pressure="critical"),
        top_processes=[],
    )
    panel.update_status(snap3)
    assert panel.mem_pressure_label.property("_last_pressure_color") == "#ff3b30"
    assert "SENTINEL_PRESSURE" not in panel.mem_pressure_label.styleSheet()
    panel.close()
