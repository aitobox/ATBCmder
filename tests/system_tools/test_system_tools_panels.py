"""Regression tests for Batch 4 AtbSysBridge and system tools P1 fixes."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QPersistentModelIndex, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QMessageBox

from atbcmder.core import i18n
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.recent import RecentEntry
from atbcmder.core.atbsys.schemas import (
    AnalyzeNode,
    AnalyzeTree,
    AppInfo,
    AppRemnant,
    CleanCategory,
    CpuInfo,
    GpuInfo,
    MemInfo,
    NetworkInfo,
    StatusSnapshot,
    UninstallPreview,
)
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel, DiskTreeModel
from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel
from atbcmder.ui.system_tools.status_bar_widget import StatusBarWidget
from atbcmder.ui.system_tools.system_status_panel import MetricHistoryGraphWidget, SystemStatusPanel
from atbcmder.ui.system_tools.treemap_widget import TreemapWidget
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel


def _flush_deferred_deletes() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


# ---------------------------------------------------------------------------
# P1-03: Scoped AtbSysBridge error/unavailable signals & isolation
# ---------------------------------------------------------------------------


def test_p1_03_scoped_signals_isolate_open_system_tool_panels(qapp, tmp_path: Path) -> None:
    """Emitting scoped error on one subsystem must not corrupt other open tool panels."""
    bridge = AtbSysBridge.instance()
    clean = CleanPanel(whitelist_file=tmp_path / "whitelist")
    analyze = DiskAnalyzePanel(target_path=str(tmp_path))
    uninstall = UninstallPanel()
    status = SystemStatusPanel()

    try:
        clean_initial = clean.step_label.text()
        analyze_initial = analyze.status_label.text()
        uninstall_initial = uninstall.step_label.text()

        # Legacy shared error_occurred must not mutate any scoped panel
        bridge.error_occurred.emit("legacy unrelated error")
        assert clean.step_label.text() == clean_initial
        assert analyze.status_label.text() == analyze_initial
        assert uninstall.step_label.text() == uninstall_initial
        assert status.status_error_label.isHidden()

        # Clean error only updates CleanPanel
        bridge.clean_error.emit("clean boom")
        assert "clean boom" in clean.step_label.text()
        assert analyze.status_label.text() == analyze_initial
        assert uninstall.step_label.text() == uninstall_initial
        assert status.status_error_label.isHidden()

        # Analyze error only updates DiskAnalyzePanel
        bridge.analyze_error.emit("analyze boom")
        assert "analyze boom" in analyze.status_label.text()
        assert uninstall.step_label.text() == uninstall_initial
        assert status.status_error_label.isHidden()

        # Uninstall error only updates UninstallPanel
        bridge.uninstall_error.emit("uninstall boom")
        assert "uninstall boom" in uninstall.step_label.text()
        assert status.status_error_label.isHidden()

        # Status error only updates SystemStatusPanel
        bridge.status_error.emit("status boom")
        assert "status boom" in status.status_error_label.text()
        assert not status.status_error_label.isHidden()
    finally:
        for panel in (clean, analyze, uninstall, status):
            panel.close()
        _flush_deferred_deletes()


def test_p1_03_missing_binary_emits_scoped_and_legacy_unavailable(qapp, monkeypatch) -> None:
    """Missing binary emits scoped *_unavailable alongside legacy bridge_unavailable."""
    bridge = AtbSysBridge()
    monkeypatch.setattr(bridge, "get_binary_path", lambda: None)

    legacy: list[str] = []
    status_u: list[str] = []
    analyze_u: list[str] = []
    clean_u: list[str] = []
    uninstall_u: list[str] = []

    bridge.bridge_unavailable.connect(legacy.append)
    bridge.status_unavailable.connect(status_u.append)
    bridge.analyze_unavailable.connect(analyze_u.append)
    bridge.clean_unavailable.connect(clean_u.append)
    bridge.uninstall_unavailable.connect(uninstall_u.append)

    assert bridge.start_status_watch() is False
    assert bridge.run_analyze("/tmp") is False
    assert bridge.run_clean_scan() is False
    assert bridge.run_clean_execute(["/tmp/x"]) is False
    assert bridge.run_uninstall_list() is False
    assert bridge.run_uninstall_preview("app") is False
    assert bridge.run_uninstall_execute("app") is False

    assert len(status_u) == 1
    assert len(analyze_u) == 1
    assert len(clean_u) == 2
    assert len(uninstall_u) == 3
    assert len(legacy) == 7


def test_p1_03_closed_panels_disconnect_scoped_signals(qapp, tmp_path: Path) -> None:
    """Closed panels must cleanly disconnect scoped bridge and theme signals."""
    bridge = AtbSysBridge.instance()
    panels = [
        CleanPanel(whitelist_file=tmp_path / "whitelist"),
        DiskAnalyzePanel(target_path=str(tmp_path)),
        UninstallPanel(),
        SystemStatusPanel(),
    ]
    for p in panels:
        p.accept()
    _flush_deferred_deletes()
    for p in panels:
        assert not shiboken6.isValid(p)

    # Emitting all scoped signals and theme_changed after close must not raise
    bridge.status_error.emit("s")
    bridge.status_unavailable.emit("s")
    bridge.analyze_error.emit("a")
    bridge.analyze_unavailable.emit("a")
    bridge.clean_error.emit("c")
    bridge.clean_unavailable.emit("c")
    bridge.uninstall_error.emit("u")
    bridge.uninstall_unavailable.emit("u")
    bridge.uninstall_result_ready.emit({"app_name": "X", "freed_bytes": 0, "success": False, "errors": ["err"]})
    ThemeManager.instance().theme_changed.emit("dark")


# ---------------------------------------------------------------------------
# P1-04: FailedToStart clears process attribute and calls deleteLater()
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "proc_attr,handler_name,error_sig_name",
    [
        ("_status_process", "_on_status_error", "status_error"),
        ("_analyze_process", "_on_analyze_error", "analyze_error"),
        ("_clean_process", "_on_clean_error", "clean_error"),
        ("_uninstall_process", "_on_uninstall_error", "uninstall_error"),
    ],
)
def test_p1_04_failed_to_start_clears_process_and_schedules_delete_later(
    qapp, proc_attr: str, handler_name: str, error_sig_name: str
) -> None:
    """FailedToStart must clear stored QProcess reference and schedule deleteLater."""
    from PySide6.QtCore import QProcess

    bridge = AtbSysBridge()
    mock_proc = MagicMock(spec=QProcess)
    setattr(bridge, proc_attr, mock_proc)
    if proc_attr == "_status_process":
        bridge._status_watch_requested = True

    scoped_errors: list[str] = []
    legacy_errors: list[str] = []
    getattr(bridge, error_sig_name).connect(scoped_errors.append)
    bridge.error_occurred.connect(legacy_errors.append)

    getattr(bridge, handler_name)(QProcess.ProcessError.FailedToStart)

    assert getattr(bridge, proc_attr) is None
    mock_proc.deleteLater.assert_called_once()
    assert len(scoped_errors) == 1
    assert len(legacy_errors) == 1
    if proc_attr == "_status_process":
        assert bridge._status_watch_requested is False


def test_p1_04_clean_and_uninstall_not_wedged_after_failed_to_start(qapp, tmp_path: Path) -> None:
    """Clean and Uninstall can start again after FailedToStart."""
    from PySide6.QtCore import QProcess

    fake_bin = tmp_path / "atbsys"
    fake_bin.touch(mode=0o755)
    bridge = AtbSysBridge(binary_path=fake_bin)

    clean_proc = MagicMock(spec=QProcess)
    bridge._clean_process = clean_proc
    bridge._on_clean_error(QProcess.ProcessError.FailedToStart)
    assert bridge._clean_process is None

    uninst_proc = MagicMock(spec=QProcess)
    bridge._uninstall_process = uninst_proc
    bridge._on_uninstall_error(QProcess.ProcessError.FailedToStart)
    assert bridge._uninstall_process is None

    with patch.object(QProcess, "start") as mock_start:
        assert bridge.run_clean_scan() is True
        assert bridge.run_uninstall_list() is True
        assert mock_start.call_count == 2


# ---------------------------------------------------------------------------
# P1-05: uninstall_done with errors uses uninstall_result_ready without double audit/popup
# ---------------------------------------------------------------------------


def test_p1_05_bridge_uninstall_done_with_errors_emits_result_not_generic_error(qapp) -> None:
    """_handle_uninstall_progress_line with errors must not emit error_occurred/uninstall_error."""
    bridge = AtbSysBridge()
    generic_errs: list[str] = []
    scoped_errs: list[str] = []
    results: list[dict] = []
    completed: list[tuple[str, int, bool]] = []

    bridge.error_occurred.connect(generic_errs.append)
    bridge.uninstall_error.connect(scoped_errs.append)
    bridge.uninstall_result_ready.connect(results.append)
    bridge.uninstall_completed.connect(lambda a, f, ok: completed.append((a, f, ok)))

    line = json.dumps({
        "type": "uninstall_done",
        "app_name": "BrokenApp",
        "freed_bytes": 4096,
        "success": False,
        "errors": ["permission denied: /Library/Foo"],
    })
    bridge._handle_uninstall_progress_line(line)

    assert generic_errs == []
    assert scoped_errs == []
    assert results == [{
        "app_name": "BrokenApp",
        "freed_bytes": 4096,
        "success": False,
        "errors": ["permission denied: /Library/Foo"],
    }]
    assert completed == [("BrokenApp", 4096, False)]


def test_p1_05_uninstall_panel_single_popup_and_single_audit_on_errors(qapp) -> None:
    """UninstallPanel handling bridge uninstall_done with errors shows 1 popup and logs 1 audit."""
    bridge = AtbSysBridge.instance()
    panel = UninstallPanel()
    app = AppInfo(name="Demo", bundle_id="com.demo", version="1.0", size_bytes=1000, path="/Applications/Demo.app")
    preview = UninstallPreview(
        plan_id="plan-1",
        app=app,
        remnants=[AppRemnant(path="/tmp/demo-cache", size_bytes=500, category="Caches", selected=True)],
        total_bytes=1500,
    )
    panel.display_preview(preview)
    panel._is_uninstalling = True

    with patch("atbcmder.core.atbsys.audit.log_uninstall_operation") as mock_audit, \
         patch.object(QMessageBox, "warning") as mock_warn:
        bridge._handle_uninstall_progress_line(json.dumps({
            "type": "uninstall_done",
            "app_name": "Demo",
            "freed_bytes": 0,
            "success": False,
            "errors": ["Operation not permitted"],
        }))

    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["success"] is False
    mock_warn.assert_called_once()
    assert "Operation not permitted" in mock_warn.call_args.args[2]
    assert panel._is_uninstalling is False
    assert panel.app_table.isEnabled() is True
    assert panel.search_edit.isEnabled() is True
    panel.close()


# ---------------------------------------------------------------------------
# P1-109 & P1-115: Theme polarity across system tools & widgets
# ---------------------------------------------------------------------------


def _center_pixel_lightness(widget) -> int:
    widget.resize(260, 120)
    img = QImage(widget.size(), QImage.Format.Format_ARGB32)
    widget.render(img)
    return img.pixelColor(img.width() // 2, img.height() // 2).lightness()


def test_p1_115_treemap_and_metric_graph_respect_light_dark_polarity(qapp) -> None:
    """TreemapWidget and MetricHistoryGraphWidget switch background polarity with ThemeManager."""
    mgr = ThemeManager.instance()
    orig_theme = mgr.get_theme()
    treemap = TreemapWidget()
    graph = MetricHistoryGraphWidget()
    try:
        mgr.apply("light")
        qapp.processEvents()
        assert _center_pixel_lightness(treemap) > 200
        assert _center_pixel_lightness(graph) > 200

        mgr.apply("dark")
        qapp.processEvents()
        assert _center_pixel_lightness(treemap) < 80
        assert _center_pixel_lightness(graph) < 80
    finally:
        treemap.close()
        graph.close()
        mgr.apply(orig_theme)


def test_p1_109_panels_use_theme_tokens_and_update_on_theme_change(qapp, tmp_path: Path) -> None:
    """CleanPanel, DiskAnalyzePanel, and UninstallPanel replace hardcoded hex with ThemeManager tokens."""
    mgr = ThemeManager.instance()
    orig_theme = mgr.get_theme()
    clean = CleanPanel(whitelist_file=tmp_path / "whitelist")
    clean.load_scan_results([
        CleanCategory(id="c1", name="Cache", risk="safe", items=1, size_bytes=1024, paths=["/tmp/c1"]),
        CleanCategory(id="c2", name="Warn", risk="warning", items=1, size_bytes=1024, paths=["/tmp/c2"]),
    ])
    analyze = DiskAnalyzePanel(target_path=str(tmp_path))
    uninstall = UninstallPanel()
    app = AppInfo(name="A", bundle_id="com.a", version="1.0", size_bytes=100, install_date="2026-01-01")
    uninstall.populate_apps([app])
    uninstall.display_preview(UninstallPreview(
        plan_id="p", app=app, remnants=[AppRemnant(path="/tmp/r", size_bytes=10, category="Caches")], total_bytes=110
    ))

    try:
        mgr.apply("dark")
        dark_tokens = mgr.tokens()
        assert dark_tokens.secondary in clean.desc_label.styleSheet()
        assert dark_tokens.text in clean.step_label.styleSheet()
        assert dark_tokens.accent in clean.freed_label.styleSheet()
        assert clean.category_table.item(0, 1).foreground().color().lightness() > 120

        assert dark_tokens.secondary in analyze.status_label.styleSheet()
        assert dark_tokens.text in analyze.summary_label.styleSheet()

        assert dark_tokens.secondary in uninstall.detail_bundle_label.styleSheet()
        assert dark_tokens.secondary in uninstall.detail_path_label.styleSheet()
        assert dark_tokens.accent in uninstall.total_footprint_label.styleSheet()
        assert uninstall.app_table.item(0, 1).foreground().color() == QColor(dark_tokens.secondary)
        assert uninstall.app_table.item(0, 3).foreground().color() == QColor(dark_tokens.secondary)
        assert uninstall.remnants_table.item(0, 1).foreground().color() == QColor(dark_tokens.secondary)

        mgr.apply("light")
        light_tokens = mgr.tokens()
        assert light_tokens.secondary in clean.desc_label.styleSheet()
        assert light_tokens.secondary in analyze.status_label.styleSheet()
        assert uninstall.app_table.item(0, 1).foreground().color() == QColor(light_tokens.secondary)
    finally:
        for p in (clean, analyze, uninstall):
            p.close()
        mgr.apply(orig_theme)


# ---------------------------------------------------------------------------
# P1-110: DiskTreeModel.sort() remaps persistent indexes
# ---------------------------------------------------------------------------


def test_p1_110_disk_tree_model_sort_remaps_persistent_indexes(qapp, tmp_path: Path) -> None:
    """Sorting DiskTreeModel must keep QPersistentModelIndex and selection synced by node identity."""
    panel = DiskAnalyzePanel(target_path=str(tmp_path))
    tree = AnalyzeTree(
        root=str(tmp_path),
        total_bytes=1000,
        nodes=[
            AnalyzeNode(
                path=str(tmp_path / "zeta"),
                bytes=700,
                is_file=False,
                children=[
                    AnalyzeNode(path=str(tmp_path / "zeta" / "b_child"), bytes=500, is_file=True),
                    AnalyzeNode(path=str(tmp_path / "zeta" / "a_child"), bytes=200, is_file=True),
                ],
            ),
            AnalyzeNode(path=str(tmp_path / "alpha"), bytes=300, is_file=True),
        ],
    )
    panel.set_tree_data(tree)
    model: DiskTreeModel = panel.tree_model

    # Initially sorted by size descending: row 0 = zeta, row 1 = alpha
    zeta_idx = model.index_for_path(str(tmp_path / "zeta"))
    a_child_idx = model.index_for_path(str(tmp_path / "zeta" / "a_child"))
    p_zeta = QPersistentModelIndex(zeta_idx)
    p_child = QPersistentModelIndex(a_child_idx)
    panel.tree_view.setCurrentIndex(a_child_idx)

    # Sort by Name ascending: alpha (row 0), zeta (row 1); a_child (row 0), b_child (row 1)
    model.sort(0, Qt.SortOrder.AscendingOrder)

    assert p_zeta.isValid() and p_zeta.row() == 1
    assert model.data(p_zeta, Qt.ItemDataRole.UserRole) == str(tmp_path / "zeta")
    assert p_child.isValid() and p_child.row() == 0
    assert model.data(p_child, Qt.ItemDataRole.UserRole) == str(tmp_path / "zeta" / "a_child")
    assert model.data(panel.tree_view.currentIndex(), Qt.ItemDataRole.UserRole) == str(tmp_path / "zeta" / "a_child")
    panel.close()


# ---------------------------------------------------------------------------
# P1-111: os.path.lexists() for broken symlinks
# ---------------------------------------------------------------------------


def test_p1_111_broken_symlinks_allowed_in_disk_analyze_and_recent_changes(qapp, tmp_path: Path) -> None:
    """Broken symlinks must be recognized via lexists() instead of skipped as missing."""
    broken = tmp_path / "broken_link"
    broken.symlink_to(tmp_path / "does_not_exist")
    assert os.path.lexists(broken) and not os.path.exists(broken)

    # DiskAnalyzePanel
    dap = DiskAnalyzePanel(target_path=str(tmp_path))
    dap.set_tree_data(AnalyzeTree(
        root=str(tmp_path),
        total_bytes=1,
        nodes=[AnalyzeNode(path=str(broken), bytes=1, is_file=True)],
    ))
    dap.tree_view.setCurrentIndex(dap.tree_model.index(0, 0))
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
         patch.object(QMessageBox, "warning") as mock_warn, \
         patch.object(AtbSysBridge, "run_analyze", return_value=True), \
         patch("atbcmder.platform.macos.send_to_trash") as mock_trash:
        dap._on_move_to_trash()
        assert dap._trash_worker is not None
        assert dap._trash_worker.wait(5000)
        qapp.processEvents()
        mock_warn.assert_not_called()
        mock_trash.assert_called_once_with(str(broken))
    dap.close()

    # RecentChangesPanel
    rcp = RecentChangesPanel()
    from datetime import datetime, timezone
    rcp.model.append_entries([RecentEntry(str(broken), False, 0, datetime.now(timezone.utc))])
    rcp.tree.setCurrentIndex(rcp.proxy.index(0, 0))
    with patch.object(QMessageBox, "warning") as mock_warn:
        assert rcp._selected_path() == str(broken)
        mock_warn.assert_not_called()
    rcp.close()


# ---------------------------------------------------------------------------
# P1-112: StatusPopup focus-out double-toggle fix
# ---------------------------------------------------------------------------


def test_p1_112_status_popup_anchor_click_does_not_double_toggle(qapp) -> None:
    """Focus-out ActivationChange before StatusBarWidget click must not immediately re-open popup."""
    widget = StatusBarWidget()
    popup = widget.popup
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(5, 5),
        QPointF(5, 5),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    try:
        # 1. Click opens popup
        widget.mousePressEvent(press_event)
        assert popup.isVisible() is True

        # 2. Simulate OS/Qt focus-out ActivationChange followed by StatusBarWidget click
        popup.changeEvent(QEvent(QEvent.Type.ActivationChange))
        assert popup.isVisible() is False
        widget.mousePressEvent(press_event)
        assert popup.isVisible() is False

        # 3. Next click re-opens popup immediately
        widget.mousePressEvent(press_event)
        assert popup.isVisible() is True

        # 4. Explicit Escape dismissal allows immediate reopen
        popup.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert popup.isVisible() is False
        widget.mousePressEvent(press_event)
        assert popup.isVisible() is True
    finally:
        popup.close()
        widget.close()


# ---------------------------------------------------------------------------
# P1-113 & P1-114: SystemStatusPanel pressure i18n, layout, refresh, retranslate_ui
# ---------------------------------------------------------------------------


def test_p1_113_memory_pressure_translated_and_net_columns_separated(qapp) -> None:
    """Memory pressure translates via Normal/Warning/Critical and net/mem columns do not overlap."""
    old_lang = i18n.current_language()
    i18n.set_language("zh_CN")
    panel = SystemStatusPanel()
    try:
        panel.resize(880, 640)
        panel.show()
        snap = StatusSnapshot(
            ts=1,
            cpu=CpuInfo(usage=41.0, cores=8, model="Apple M1"),
            memory=MemInfo(used_gb=8.0, total_gb=16.0, pressure="nominal"),
            network=NetworkInfo(rx_bps=1024, tx_bps=512, interface="en0"),
            gpu=GpuInfo(usage=41.0, model="Apple M1"),
        )
        panel.update_status(snap)
        qapp.processEvents()

        assert panel.mem_swap_label.text() == i18n.tr("Normal")
        assert panel.mem_swap_label.text() != "Nominal"

        snap_warn = StatusSnapshot(memory=MemInfo(used_gb=12.0, total_gb=16.0, pressure="warn"))
        panel.update_status(snap_warn)
        assert panel.mem_swap_label.text() == i18n.tr("Warning")

        snap_crit = StatusSnapshot(memory=MemInfo(used_gb=15.0, total_gb=16.0, pressure="critical"))
        panel.update_status(snap_crit)
        assert panel.mem_swap_label.text() == i18n.tr("Critical")

        # Left-column gpu_label right edge must stay left of right-column net_total_title_label
        gpu_right = panel.gpu_label.mapTo(panel, QPoint(panel.gpu_label.width(), 0)).x()
        session_left = panel.net_total_title_label.mapTo(panel, QPoint(0, 0)).x()
        assert gpu_right < session_left
    finally:
        panel.close()
        i18n.set_language(old_lang)


def test_p1_114_manual_refresh_and_complete_retranslate_ui(qapp, monkeypatch) -> None:
    """Refresh button triggers status poll and retranslate_ui updates all static labels + snapshot."""
    old_lang = i18n.current_language()
    i18n.set_language("en")
    bridge = AtbSysBridge.instance()
    watch_mock = MagicMock(return_value=True)
    monkeypatch.setattr(bridge, "start_status_watch", watch_mock)

    panel = SystemStatusPanel()
    try:
        snap = StatusSnapshot(
            ts=1,
            cpu=CpuInfo(usage=35.0, cores=8, model="Apple M1"),
            memory=MemInfo(used_gb=8.0, total_gb=16.0, pressure="nominal"),
            network=NetworkInfo(rx_bps=1000, tx_bps=500, interface="en0"),
        )
        panel.update_status(snap)
        rx_before = panel._total_rx_bytes
        tx_before = panel._total_tx_bytes
        hist_len = len(panel._history)

        panel.btn_refresh.click()
        watch_mock.assert_called_once()

        i18n.set_language("zh_CN")
        panel.retranslate_ui()

        assert panel.header_title.text() == i18n.tr("System Monitor")
        assert panel.mem_pressure_title_label.text() == i18n.tr("Pressure:")
        assert panel.mem_used_title_label.text() == i18n.tr("Used:")
        assert panel.mem_free_title_label.text() == i18n.tr("Free:")
        assert panel.mem_total_title_label.text() == i18n.tr("Total:")
        assert panel.mem_swap_title_label.text() == i18n.tr("Swap / Pressure:")
        assert panel.net_interface_title_label.text() == i18n.tr("Interface:")
        assert panel.battery_title_label.text() == i18n.tr("Battery:")
        assert panel.net_rx_title_label.text() == i18n.tr("Download Rate:")
        assert panel.net_tx_title_label.text() == i18n.tr("Upload Rate:")
        assert panel.gpu_title_label.text() == i18n.tr("GPU:")
        assert panel.net_total_title_label.text() == i18n.tr("Session Transfer:")
        assert panel.proc_filter_label.text() == i18n.tr("Filter:")
        assert panel.mem_swap_label.text() == i18n.tr("Normal")
        assert panel.cpu_cores_label.text() == i18n.tr("%1 Cores").replace("%1", "8")

        # Retranslating must not duplicate history samples or inflate session network counters
        assert len(panel._history) == hist_len
        assert panel._total_rx_bytes == rx_before
        assert panel._total_tx_bytes == tx_before
    finally:
        panel.close()
        i18n.set_language(old_lang)


# ---------------------------------------------------------------------------
# P1-116: UninstallPanel disables app_table & search_edit and guards selection
# ---------------------------------------------------------------------------


def test_p1_116_uninstall_disables_table_and_search_and_guards_selection(qapp) -> None:
    """Active uninstall disables app_table/search_edit, guards selection changes, and restores state."""
    panel = UninstallPanel()
    app1 = AppInfo(name="App1", bundle_id="com.app1", version="1.0", size_bytes=1000)
    app2 = AppInfo(name="App2", bundle_id="com.app2", version="1.0", size_bytes=2000)
    panel.populate_apps([app1, app2])
    preview1 = UninstallPreview(plan_id="plan-1", app=app1, remnants=[], total_bytes=1000)
    panel.display_preview(preview1)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True), \
         patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_preview") as mock_preview, \
         patch("atbcmder.core.atbsys.bridge.AtbSysBridge.cancel_uninstall") as mock_cancel:
        panel._execute_uninstall(remnants_only=False)
        assert panel._is_uninstalling is True
        assert panel.app_table.isEnabled() is False
        assert panel.search_edit.isEnabled() is False

        # Selection change guard must prevent aborting active uninstall or requesting preview
        panel.app_table.selectRow(1)
        panel._on_app_selection_changed()
        mock_cancel.assert_not_called()
        mock_preview.assert_not_called()
        assert panel._selected_app == app1

    # Bridge error restores app_table and search_edit
    panel._on_bridge_error("failed")
    assert panel._is_uninstalling is False
    assert panel.app_table.isEnabled() is True
    assert panel.search_edit.isEnabled() is True

    # Failed start also restores app_table and search_edit
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=False):
        panel._execute_uninstall(remnants_only=False)
        assert panel._is_uninstalling is False
        assert panel.app_table.isEnabled() is True
        assert panel.search_edit.isEnabled() is True

    # Bridge unavailable also restores app_table and search_edit
    panel._is_uninstalling = True
    panel.app_table.setEnabled(False)
    panel.search_edit.setEnabled(False)
    panel._on_bridge_unavailable("missing")
    assert panel._is_uninstalling is False
    assert panel.app_table.isEnabled() is True
    assert panel.search_edit.isEnabled() is True
    panel.close()


def test_p1_05_sandbox_app_trashed_remnant_errors_single_partial_popup_and_audit(
    qapp, qtbot, tmp_path: Path, monkeypatch
) -> None:
    """Sandboxed uninstall with app already trashed + bridge errors logs once and shows partial warning once."""
    from atbcmder.ui.system_tools import uninstall_panel as up

    bundle = tmp_path / "Target.app"
    bundle.mkdir()
    panel = UninstallPanel()
    app = AppInfo(name="Target", bundle_id="com.target.app", version="1.0", size_bytes=5000, path=str(bundle))
    remnant = AppRemnant(path=str(tmp_path / "cache"), size_bytes=100, category="Caches", selected=True)
    preview = UninstallPreview(plan_id="plan-sbx", app=app, remnants=[remnant], total_bytes=5100)
    panel.display_preview(preview)

    bridge = AtbSysBridge.instance()
    with patch.object(up, "is_sandboxed", return_value=True), \
         patch.object(up, "_reviewed_app_is_current", return_value=True), \
         patch.object(up, "send_to_trash"), \
         patch.object(bridge, "run_uninstall_execute", return_value=True), \
         patch("atbcmder.core.atbsys.audit.log_uninstall_operation") as mock_audit, \
         patch.object(QMessageBox, "warning") as mock_warn:
        panel._execute_uninstall(remnants_only=False)
        qtbot.waitUntil(lambda: panel._app_trashed and panel._trash_worker is None, timeout=5000)
        assert panel._app_trashed is True
        bridge._handle_uninstall_progress_line(json.dumps({
            "type": "uninstall_done",
            "app_name": "Target",
            "freed_bytes": 5000,
            "success": False,
            "errors": ["remnant locked"],
        }))

    mock_audit.assert_called_once()
    assert mock_audit.call_args.kwargs["success"] is False
    mock_warn.assert_called_once()
    assert "Partially" in mock_warn.call_args.args[1]
    assert "remnant locked" in mock_warn.call_args.args[2]
    assert panel.app_table.isEnabled() is True
    assert panel.search_edit.isEnabled() is True
    panel.close()


def test_p1_114_sandbox_retranslate_and_refresh_syncs_bridge_history(qapp, monkeypatch) -> None:
    """Sandbox Running Applications labels/statuses and newer bridge history refresh cleanly."""
    from atbcmder.ui.system_tools.system_status_panel import RunningAppInfo, RunningAppsWorker

    old_lang = i18n.current_language()
    i18n.set_language("en")
    bridge = AtbSysBridge.instance()
    monkeypatch.setattr(bridge, "start_status_watch", MagicMock(return_value=True))
    monkeypatch.setattr("atbcmder.ui.system_tools.system_status_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr(RunningAppsWorker, "start", lambda self: None)

    panel = SystemStatusPanel()
    try:
        panel.slot_apps_updated([RunningAppInfo(name="Safari", pid=101, bundle_id="com.apple.Safari", status="Active")])
        # Push a newer snapshot directly onto bridge history and trigger refresh
        newer = StatusSnapshot(cpu=CpuInfo(usage=72.0, cores=10, model="Apple M2"))
        bridge._history.append(newer)
        panel._manual_refresh()
        assert "72%" in panel.cpu_usage_label.text()

        i18n.set_language("zh_CN")
        panel.retranslate_ui()
        assert panel.apps_filter_label.text() == i18n.tr("Filter:")
        assert panel.apps_table.item(0, 3).text() == i18n.tr("Active")
    finally:
        panel.close()
        i18n.set_language(old_lang)


def test_p1_115_theme_change_event_triggers_repaint_without_apply(qapp, monkeypatch) -> None:
    """ThemeChange QEvent updates widget theme rendering even without ThemeManager.theme_changed."""
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens

    mgr = ThemeManager.instance()
    treemap = TreemapWidget()
    graph = MetricHistoryGraphWidget()
    try:
        dark_tokens = resolve_tokens(AppearanceState(dark=True))
        # Patch the class so undoing it leaves no instance attribute on the shared manager.
        monkeypatch.setattr(ThemeManager, "tokens", lambda _self: dark_tokens)
        monkeypatch.setattr(ThemeManager, "is_dark", lambda _self: True)
        QCoreApplication.sendEvent(treemap, QEvent(QEvent.Type.ThemeChange))
        QCoreApplication.sendEvent(graph, QEvent(QEvent.Type.PaletteChange))
        assert _center_pixel_lightness(treemap) < 80
        assert _center_pixel_lightness(graph) < 80
    finally:
        treemap.close()
        graph.close()

