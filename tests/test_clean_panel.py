"""Tests for CleanPanel two-stage system cleaner, execution gating, and AtbSysBridge integration."""

from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.atbsys.schemas import CleanCategory
from atbcmder.ui.system_tools.clean_panel import CleanPanel, WhitelistDialog


def test_clean_panel_initial_state(qapp):
    """Verify CleanPanel initial state strictly disables execution before scan and matches disk analyzer size."""
    panel = CleanPanel()
    assert panel.execute_button.isEnabled() is False
    assert panel.scan_button.isEnabled() is True
    assert panel.progress_bar.value() == 0
    assert panel.category_table.rowCount() == 0
    assert panel.size().width() == 1020
    assert panel.size().height() == 680
    assert panel.minimumWidth() == 720
    assert panel.minimumHeight() == 480
    panel.close()


def test_clean_panel_scan_results(qapp):
    """Verify loading scan results populates categories, checks safe ones, and unlocks execute button."""
    panel = CleanPanel()
    categories = [
        CleanCategory(
            id="caches",
            name="App Caches",
            risk="safe",
            items=10,
            size_bytes=1048576,
            paths=["/path/to/cache1", "/path/to/cache2"],
            description="User application cache files",
        ),
        CleanCategory(
            id="dev",
            name="Dev Artifacts",
            risk="warning",
            items=5,
            size_bytes=2097152,
            paths=["/path/to/node_modules"],
            description="Build artifacts and package caches",
        ),
    ]
    panel.load_scan_results(categories)

    assert panel.execute_button.isEnabled() is True
    assert panel.total_size_label.text() != ""
    assert panel.category_table.rowCount() == 2

    # Safe category checked by default
    item_safe = panel.category_table.item(0, 0)
    assert item_safe.checkState() == Qt.CheckState.Checked

    # Warning category unchecked by default
    item_warn = panel.category_table.item(1, 0)
    assert item_warn.checkState() == Qt.CheckState.Unchecked

    # Initial selected size reflects only checked category (1 MB)
    assert "1.0 MB" in panel.total_size_label.text() or "1 MB" in panel.total_size_label.text()


def test_clean_panel_category_toggles_and_gating(qapp):
    """Verify toggling category checkboxes updates reclaimable size and gates execution button."""
    panel = CleanPanel()
    categories = [
        CleanCategory(id="c1", name="Cat 1", risk="safe", items=2, size_bytes=1024, paths=["/p1"]),
        CleanCategory(id="c2", name="Cat 2", risk="warning", items=3, size_bytes=2048, paths=["/p2"]),
    ]
    panel.load_scan_results(categories)
    assert panel.execute_button.isEnabled() is True

    # Check the second category
    panel.category_table.item(1, 0).setCheckState(Qt.CheckState.Checked)
    assert "3.0 KB" in panel.total_size_label.text() or "3 KB" in panel.total_size_label.text()

    # Uncheck both
    panel.category_table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    panel.category_table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)

    # When 0 items selected, execute button must be disabled
    assert panel.execute_button.isEnabled() is False

    # Re-check one
    panel.category_table.item(0, 0).setCheckState(Qt.CheckState.Checked)
    assert panel.execute_button.isEnabled() is True


def test_clean_panel_whitelist_exclusion(qapp):
    """Verify whitelist filters out excluded paths from execution."""
    panel = CleanPanel()
    categories = [
        CleanCategory(
            id="caches",
            name="Caches",
            risk="safe",
            items=3,
            size_bytes=3000,
            paths=["/var/cache/app1", "/var/cache/keep_me", "/var/cache/app3"],
        )
    ]
    panel.load_scan_results(categories)

    # Add "/var/cache/keep_me" to whitelist
    panel.set_whitelist(["/var/cache/keep_me"])
    selected_paths = panel.get_selected_clean_paths()

    assert "/var/cache/app1" in selected_paths
    assert "/var/cache/app3" in selected_paths
    assert "/var/cache/keep_me" not in selected_paths


def test_clean_panel_execution_confirmation_and_progress(qapp):
    """Verify execution flow: confirmation dialog, progress streaming, and completion."""
    panel = CleanPanel()
    categories = [
        CleanCategory(
            id="c1",
            name="Logs",
            risk="safe",
            items=2,
            size_bytes=2048,
            paths=["/var/log/a.log", "/var/log/b.log"],
        )
    ]
    panel.load_scan_results(categories)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_clean_execute", return_value=True) as mock_exec,          patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel.execute_button.click()
        mock_exec.assert_called_once_with(["/var/log/a.log", "/var/log/b.log"])

    # Simulate progress updates from AtbSysBridge
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    bridge = AtbSysBridge.instance()

    bridge.clean_progress.emit(1, 2, 1024)
    assert panel.progress_bar.value() == 50
    assert "1.0 KB" in panel.freed_label.text() or "1 KB" in panel.freed_label.text()

    from atbcmder.core.atbsys.schemas import CleanResult
    bridge.clean_result_ready.emit(CleanResult(freed_bytes=2048))
    assert panel.progress_bar.value() == 100
    assert "2.0 KB" in panel.freed_label.text() or "2 KB" in panel.freed_label.text()
    assert panel.scan_button.isEnabled() is True
    assert panel.category_table.rowCount() == 0
    assert panel._categories == []
    assert panel.execute_button.isEnabled() is False


def test_clean_panel_execution_rejected(qapp):
    """Verify clean execution is cancelled if user rejects confirmation dialog."""
    panel = CleanPanel()
    categories = [
        CleanCategory(id="c1", name="Logs", risk="safe", items=1, size_bytes=100, paths=["/a.log"])
    ]
    panel.load_scan_results(categories)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_clean_execute") as mock_exec,          patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
        panel.execute_button.click()
        assert not mock_exec.called


def test_whitelist_dialog(qapp):
    """Verify WhitelistDialog allows adding and removing paths."""
    dlg = WhitelistDialog(current_whitelist=["/tmp/keep"])
    assert "/tmp/keep" in dlg.get_whitelist()

    dlg.add_path("/tmp/another")
    assert "/tmp/another" in dlg.get_whitelist()


def test_main_window_clean_system_menu(qapp):
    """Verify MainWindow has Clean System action in Tools menu and cmd_CleanSystem."""
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    tools_actions = [a.text().replace("&", "") for a in win.tools_menu.actions()]
    assert any("Clean System" in a for a in tools_actions)

    with patch.object(win, "_open_clean_panel") as mock_open:
        win.cmd_CleanSystem()
        assert mock_open.called

    panel = win._open_clean_panel()
    assert panel is not None
    with patch.object(win, "_navigate_to_file") as mock_nav:
        panel.open_in_panel_requested.emit("/test/dummy/path")
        assert mock_nav.called
        assert mock_nav.call_args[0][0] == "/test/dummy/path"

    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_clean_panel_whitelist_persistence(qapp, tmp_path):
    """Verify whitelist loads from and persists to ~/.config/atbsys/whitelist file."""
    whitelist_file = tmp_path / "atbsys" / "whitelist"
    panel1 = CleanPanel(whitelist_file=str(whitelist_file))
    assert panel1.get_whitelist() == []

    # Update whitelist
    panel1.set_whitelist(["/tmp/safe_folder", "/tmp/safe_app"])
    assert whitelist_file.exists()

    # Create new instance with the same file
    panel2 = CleanPanel(whitelist_file=str(whitelist_file))
    assert "/tmp/safe_folder" in panel2.get_whitelist()
    assert "/tmp/safe_app" in panel2.get_whitelist()


def test_clean_panel_error_resets_progress(qapp):
    """Verify bridge errors reset progress bar and re-enable buttons."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge

    panel = CleanPanel()
    panel.progress_bar.setRange(0, 0)
    panel.progress_bar.setValue(50)

    bridge = AtbSysBridge.instance()
    bridge.error_occurred.emit("Test disk error")

    assert panel.progress_bar.maximum() == 100
    assert panel.progress_bar.value() == 0
    assert panel.scan_button.isEnabled() is True
    assert "Error: Test disk error" in panel.step_label.text()


def test_clean_panel_table_sorting_by_headers(qapp):
    """Verify category_table enables sorting, shows indicator, and sorts items, size, and risk accurately."""
    panel = CleanPanel()
    assert panel.category_table.isSortingEnabled() is True
    header = panel.category_table.horizontalHeader()
    assert header.sectionsClickable() is True
    assert header.isSortIndicatorShown() is True

    categories = [
        CleanCategory(id="cat_c", name="C Logs", risk="warning", items=100, size_bytes=1024 * 100, paths=["/p1"]),
        CleanCategory(id="cat_a", name="A Cache", risk="safe", items=5, size_bytes=1024 * 1024 * 500, paths=["/p2"]),
        CleanCategory(id="cat_b", name="B Trash", risk="danger", items=25, size_bytes=1024 * 1024 * 1024 * 2, paths=["/p3"]),
    ]
    panel.load_scan_results(categories)
    assert panel.category_table.rowCount() == 3

    # 1. Sort by Category (Column 0) Ascending
    panel.category_table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["A Cache", "B Trash", "C Logs"]

    # Category (Column 0) Descending
    panel.category_table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["C Logs", "B Trash", "A Cache"]

    # 2. Sort by Items (Column 2) - numeric: 5 < 25 < 100
    panel.category_table.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["A Cache", "B Trash", "C Logs"]

    panel.category_table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["C Logs", "B Trash", "A Cache"]

    # 3. Sort by Size (Column 3) - numeric bytes: 100KB < 500MB < 2GB
    panel.category_table.sortByColumn(3, Qt.SortOrder.AscendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["C Logs", "A Cache", "B Trash"]

    panel.category_table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["B Trash", "A Cache", "C Logs"]

    # 4. Sort by Risk (Column 1) - Safe (1) < Warning (2) < Danger (3)
    panel.category_table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["A Cache", "C Logs", "B Trash"]

    panel.category_table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    assert [panel.category_table.item(r, 0).text() for r in range(3)] == ["B Trash", "C Logs", "A Cache"]

    # 5. Verify toggling checkbox on sorted table correctly selects paths & updates size
    # After sorting by size descending: Row 0 is "B Trash" (2GB), Row 1 is "A Cache" (500MB), Row 2 is "C Logs" (100KB)
    panel.category_table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
    # Check Row 0 ("B Trash")
    panel.category_table.item(0, 0).setCheckState(Qt.CheckState.Checked)
    # Uncheck Row 1 ("A Cache")
    panel.category_table.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
    # Check Row 2 ("C Logs")
    panel.category_table.item(2, 0).setCheckState(Qt.CheckState.Checked)

    paths = panel.get_selected_clean_paths()
    assert "/p3" in paths
    assert "/p1" in paths
    assert "/p2" not in paths

    # 6. Test direct user mouse click on header section
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    panel.show()
    pos = QPoint(header.sectionPosition(0) + 10, max(5, header.height() // 2))
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert header.sortIndicatorSection() == 0

    panel.close()


def test_clean_panel_sandbox_and_fda_banner(qapp):
    """Verify FDA banner displays only when sandboxed without Full Disk Access."""
    from unittest.mock import patch
    from atbcmder.core.atbsys.schemas import CleanCategory

    # Case 1: Non-sandboxed (banner hidden)
    with patch("atbcmder.ui.system_tools.clean_panel.is_sandboxed", return_value=False):
        panel = CleanPanel()
        assert panel.fda_banner.isHidden() is True
        panel.close()

    # Case 2: Sandboxed without Full Disk Access (banner visible)
    with patch("atbcmder.ui.system_tools.clean_panel.is_sandboxed", return_value=True), \
         patch("atbcmder.ui.system_tools.clean_panel.has_full_disk_access", return_value=False):
        panel = CleanPanel()
        assert panel.fda_banner.isHidden() is False

        # Open settings button
        with patch("atbcmder.ui.system_tools.clean_panel.open_full_disk_access_settings") as mock_open:
            panel.btn_open_fda.click()
            mock_open.assert_called_once()

        # Scan returns 0 bytes -> informative guidance in step_label
        empty_cats = [CleanCategory(id="c1", name="C1", risk="safe", items=0, size_bytes=0, paths=[])]
        panel._on_scan_completed(empty_cats)
        assert panel.fda_banner.isHidden() is False
        assert "Full Disk Access is required" in panel.step_label.text()
        panel.close()

    # Case 3: Sandboxed WITH Full Disk Access (banner hidden)
    with patch("atbcmder.ui.system_tools.clean_panel.is_sandboxed", return_value=True), \
         patch("atbcmder.ui.system_tools.clean_panel.has_full_disk_access", return_value=True):
        panel = CleanPanel()
        assert panel.fda_banner.isHidden() is True
        panel.close()


def test_clean_panel_default_group_by_category(qapp, tmp_path):
    """Verify that CleanPanel's application clean view defaults to Group by Category."""
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView
    from atbcmder.core.atbsys.schemas import CleanScanResult, CleanItem
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    # Default selection in combobox must be GROUP_BY_CATEGORY
    assert view.grouping.currentData() == ApplicationCleanView.GROUP_BY_CATEGORY
    assert view.grouping.currentIndex() == 0
    assert view.grouping.currentText() == tr("Group by category")

    # Load multi-category and multi-app scan
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="p" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=300,
        items=[
            CleanItem(id="item-1", app_id="app.one", app_name="AppOne", category_id="user_caches", kind="cache", path=str(tmp_path / "app1/cache"), size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="item-2", app_id="app.two", app_name="AppTwo", category_id="user_caches", kind="cache", path=str(tmp_path / "app2/cache"), size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="item-3", app_id="app.one", app_name="AppOne", category_id="system_logs", kind="log", path=str(tmp_path / "app1/log"), size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
        ],
    )
    panel.load_scan_result(scan)

    # In default category grouping: root items are Categories (user_caches, system_logs)
    assert view.model.rowCount() == 2
    root_texts = {view.model.item(r, 0).text() for r in range(view.model.rowCount())}
    assert tr("User Caches") in root_texts
    assert tr("System & App Logs") in root_texts

    # Switch to Group by application
    view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    assert view.grouping.currentData() == ApplicationCleanView.GROUP_BY_APPLICATION
    assert view.model.rowCount() == 2
    app_root_texts = {view.model.item(r, 0).text() for r in range(view.model.rowCount())}
    assert "AppOne" in app_root_texts
    assert "AppTwo" in app_root_texts

    # Switch back to Group by category
    view.set_grouping(ApplicationCleanView.GROUP_BY_CATEGORY)
    assert view.grouping.currentData() == ApplicationCleanView.GROUP_BY_CATEGORY
    assert view.model.rowCount() == 2
    cat_root_texts = {view.model.item(r, 0).text() for r in range(view.model.rowCount())}
    assert tr("User Caches") in cat_root_texts

    # Retranslate preserves category grouping
    panel.retranslate_ui()
    assert view.grouping.currentData() == ApplicationCleanView.GROUP_BY_CATEGORY
    assert view.grouping.currentText() == tr("Group by category")

    panel.close()


def test_clean_panel_group_bytes_excludes_unknown_items(qapp, tmp_path):
    """Verify group size sums calculated items and excludes unknown items."""
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView
    from atbcmder.core.atbsys.schemas import CleanScanResult, CleanItem
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    # Subgroup 1: Mixed known (100B + 200B) & unknown item
    # Subgroup 2: Purely unknown item
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="g" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=300,
        items=[
            CleanItem(id="item-1", app_id="unidentified", app_name="", category_id="system_logs", kind="log", path=str(tmp_path / "lemon.log"), size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="item-2", app_id="unidentified", app_name="", category_id="system_logs", kind="log", path=str(tmp_path / "crash.log"), size_bytes=200, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="item-3", app_id="unidentified", app_name="", category_id="system_logs", kind="log", path=str(tmp_path / "protected.log"), size_known=False, eligibility="kept", reason_code="unavailable", selected=False, risk="safe"),
            CleanItem(id="item-4", app_id="com.tencent.xinWeChat", app_name="WeChat", category_id="system_logs", kind="log", path=str(tmp_path / "wechat.log"), size_known=False, eligibility="kept", reason_code="app_running", selected=False, risk="safe"),
        ],
    )
    panel.load_scan_result(scan)

    # In category grouping:
    # Root category: System & App Logs (should sum known items: 100 + 200 = 300 B)
    root_item = view.model.item(0, 0)
    root_size_cell = view.model.item(0, 1)
    assert root_size_cell.text() == "300 B"

    # Subgroups under root:
    # Unidentified caches should sum 100 + 200 = 300 B (excluding protected.log)
    # WeChat should display Unknown (tr("Unknown"))
    subgroup_map = {root_item.child(r, 0).text(): root_item.child(r, 1).text() for r in range(root_item.rowCount())}
    assert subgroup_map[tr("Unidentified caches")] == "300 B"
    assert subgroup_map["WeChat"] == tr("Unknown")

    panel.close()


def test_clean_panel_update_execution_results(qapp, tmp_path):
    """Verify that execution results mark completed items as cleaned and failed items with reasons."""
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView
    from atbcmder.core.atbsys.schemas import CleanScanResult, CleanItem, CleanResult
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    p1 = str(tmp_path / "cache1")
    p2 = str(tmp_path / "cache2")
    p3 = str(tmp_path / "cache3")

    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="e" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=600,
        items=[
            CleanItem(id="i1", app_id="app.a", app_name="AppA", category_id="user_caches", kind="cache", path=p1, size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="i2", app_id="app.a", app_name="AppA", category_id="user_caches", kind="cache", path=p2, size_bytes=200, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="i3", app_id="app.b", app_name="AppB", category_id="user_caches", kind="cache", path=p3, size_bytes=300, size_known=True, eligibility="ready", selected=True, risk="safe"),
        ],
    )
    panel.load_scan_result(scan)
    assert panel.execute_button.isEnabled() is True

    # Simulate execution result: p1 & p2 cleaned, p3 failed due to running app
    result = CleanResult(
        type="clean_done",
        freed_bytes=300,
        completed_paths=[p1, p2],
        failed_paths=[p3],
        errors=[f"{p3}: application state is running; keeping target"],
        status="partial",
    )
    panel._on_clean_result(result)

    # Application view must NOT be cleared!
    assert view.model.rowCount() > 0
    assert panel.execute_button.isEnabled() is False
    assert panel.scan_button.isEnabled() is True

    # Check root category and sub-items
    cat_node = view.model.item(0, 0)
    assert cat_node.text() == tr("User Caches")

    # In category grouping: children are AppA and AppB
    subgroups = {cat_node.child(r, 0).text(): cat_node.child(r, 0) for r in range(cat_node.rowCount())}
    assert "AppA" in subgroups
    assert "AppB" in subgroups

    # Under AppA: p1 and p2 are cleaned (status Cleaned, size 0 B, uncheckable)
    appa_node = subgroups["AppA"]
    leaf1 = appa_node.child(0, 0)
    leaf1_size = appa_node.child(0, 1)
    leaf1_status = appa_node.child(0, 2)
    assert leaf1.isCheckable() is False
    assert leaf1_status.text() == tr("Cleaned")
    assert leaf1_size.text() == "0 B"

    # Under AppB: p3 failed (status Application is running, uncheckable)
    appb_node = subgroups["AppB"]
    leaf3 = appb_node.child(0, 0)
    leaf3_status = appb_node.child(0, 2)
    assert leaf3.isCheckable() is False
    assert leaf3_status.text() == tr("Application is running")
    assert "application state is running" in leaf3_status.toolTip()

    # Switch grouping to application mode: cleaned & failed statuses are preserved
    view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    app_nodes = {view.model.item(r, 0).text(): view.model.item(r, 0) for r in range(view.model.rowCount())}
    assert "AppA" in app_nodes
    assert "AppB" in app_nodes

    # Leaves under AppA in app grouping should still show Cleaned
    appa_root = app_nodes["AppA"]
    cat_child = appa_root.child(0, 0)
    assert cat_child.child(0, 2).text() == tr("Cleaned")

    panel.close()


def test_clean_panel_execution_failure_retains_tree_and_shows_error(qapp, tmp_path):
    """Verify that when clean execution encounters errors (e.g. permission denied),

    the tree view is NOT wiped by error_occurred, failed items are highlighted in red,
    and progress bar is properly updated.
    """
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.core.atbsys.schemas import CleanScanResult, CleanItem, CleanResult
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    p1 = str(tmp_path / "cache1")
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="e" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=1000,
        items=[
            CleanItem(id="i1", app_id="app.npm", app_name="npm", category_id="dev_artifacts", kind="cache", path=p1, size_bytes=1000, size_known=True, eligibility="ready", selected=True, risk="warning"),
        ],
    )
    panel.load_scan_result(scan)
    assert view.model.rowCount() > 0

    # Start execution simulation
    panel._is_cleaning = True
    panel.progress_bar.setValue(100)

    # Bridge signals partial/failed result
    bridge = AtbSysBridge.instance()
    err_msg = f"Cleanup was incomplete: {p1}: removeat foo: permission denied"
    result = CleanResult(
        type="clean_done",
        freed_bytes=0,
        completed_paths=[],
        failed_paths=[p1],
        errors=[f"{p1}: removeat foo: permission denied"],
        status="failed",
    )

    # Emit error_occurred then clean_result_ready (the exact sequence bridge emits)
    bridge.error_occurred.emit(err_msg)
    bridge.clean_result_ready.emit(result)

    # 1. View must NOT be cleared!
    assert view.model.rowCount() > 0
    # 2. Progress bar must be 0 because 0 bytes were freed
    assert panel.progress_bar.value() == 0
    # 3. Step label must mention failure
    assert "1" in panel.step_label.text()
    # 4. Check the leaf item status in application_view
    cat_node = view.model.item(0, 0)
    subgroup = cat_node.child(0, 0)
    leaf = subgroup.child(0, 0)
    leaf_status = subgroup.child(0, 2)
    assert leaf_status.text() == tr("Permission denied")
    assert leaf.isCheckable() is False

    panel.close()



def test_clean_panel_reveal_in_finder(qapp, tmp_path):
    """Verify Reveal in Finder button enables on leaf path selection and reveals in Finder."""
    from unittest.mock import patch
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView
    from atbcmder.core.atbsys.schemas import CleanScanResult, CleanItem
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    # Initially, button is disabled
    assert hasattr(panel, "btn_reveal_finder"), "CleanPanel must have btn_reveal_finder"
    assert panel.btn_reveal_finder.isEnabled() is False
    assert panel.btn_reveal_finder.text() == tr("Reveal in Finder")

    p1 = str(tmp_path / "cache1")
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="r" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=100,
        items=[
            CleanItem(id="i1", app_id="app.a", app_name="AppA", category_id="user_caches", kind="cache", path=p1, size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
        ],
    )
    panel.load_scan_result(scan)

    # After loading, no row is focused yet -> disabled
    assert panel.btn_reveal_finder.isEnabled() is False

    # Focus category root (row 0, depth 0) -> no path -> disabled
    root_idx = view.proxy.index(0, 0)
    view.tree.setCurrentIndex(root_idx)
    assert panel.btn_reveal_finder.isEnabled() is False

    # Expand to subgroup (AppA) and focus it -> no path -> disabled
    view.tree.expandAll()
    subgroup_src = view.model.item(0, 0).child(0, 0).index()
    subgroup_proxy = view.proxy.mapFromSource(subgroup_src)
    view.tree.setCurrentIndex(subgroup_proxy)
    assert panel.btn_reveal_finder.isEnabled() is False

    # Focus leaf row (contains p1) -> has path -> enabled
    leaf_src = view.model.item(0, 0).child(0, 0).child(0, 0).index()
    leaf_proxy = view.proxy.mapFromSource(leaf_src)
    view.tree.setCurrentIndex(leaf_proxy)
    assert panel.btn_reveal_finder.isEnabled() is True
    assert view.current_selected_path() == p1

    # Click button -> invokes reveal
    with patch("subprocess.run") as mock_run:
        panel.btn_reveal_finder.click()
        assert mock_run.called
        args = mock_run.call_args[0][0]
        assert p1 in args

    # Move focus back to root category -> disabled again
    view.tree.setCurrentIndex(root_idx)
    assert panel.btn_reveal_finder.isEnabled() is False

    # Double click on leaf row -> invokes reveal
    view.tree.setCurrentIndex(leaf_proxy)
    with patch("subprocess.run") as mock_run:
        view.tree.doubleClicked.emit(leaf_proxy)
        assert mock_run.called
        args = mock_run.call_args[0][0]
        assert p1 in args

    panel.close()


def test_clean_panel_open_in_panel(qapp, tmp_path):
    """Verify Open in ATBCmder Panel button enables on leaf path and emits signal."""
    from atbcmder.core.atbsys.schemas import CleanScanResult, CleanItem
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    # Initially, button is disabled
    assert hasattr(panel, "btn_open_in_panel"), "CleanPanel must have btn_open_in_panel"
    assert panel.btn_open_in_panel.isEnabled() is False
    assert panel.btn_open_in_panel.text() == tr("Open in ATBCmder Panel")

    p1 = str(tmp_path / "cache1")
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="o" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=100,
        items=[
            CleanItem(id="i1", app_id="app.a", app_name="AppA", category_id="user_caches", kind="cache", path=p1, size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
        ],
    )
    panel.load_scan_result(scan)

    # After loading, no row is focused -> disabled
    assert panel.btn_open_in_panel.isEnabled() is False

    # Focus category root -> disabled
    root_idx = view.proxy.index(0, 0)
    view.tree.setCurrentIndex(root_idx)
    assert panel.btn_open_in_panel.isEnabled() is False

    # Expand to subgroup (AppA) and focus it -> disabled
    view.tree.expandAll()
    subgroup_src = view.model.item(0, 0).child(0, 0).index()
    subgroup_proxy = view.proxy.mapFromSource(subgroup_src)
    view.tree.setCurrentIndex(subgroup_proxy)
    assert panel.btn_open_in_panel.isEnabled() is False

    # Focus leaf row -> enabled
    leaf_src = view.model.item(0, 0).child(0, 0).child(0, 0).index()
    leaf_proxy = view.proxy.mapFromSource(leaf_src)
    view.tree.setCurrentIndex(leaf_proxy)
    assert panel.btn_open_in_panel.isEnabled() is True

    # Connect receiver to signal
    received_paths = []
    panel.open_in_panel_requested.connect(lambda p: received_paths.append(p))

    # Click button -> emits signal
    panel.btn_open_in_panel.click()
    assert received_paths == [p1]

    # Move focus back to root category -> disabled again
    view.tree.setCurrentIndex(root_idx)
    assert panel.btn_open_in_panel.isEnabled() is False

    panel.close()


def test_atbsys_bridge_running_apps_token_string(monkeypatch):
    """Verify AtbSysBridge._get_running_apps_token_string extracts tokens and injects into QProcess."""
    from PySide6.QtCore import QProcess
    from atbcmder.core.atbsys.bridge import AtbSysBridge

    # 1. Environment variable override
    monkeypatch.setenv("ATBSYS_RUNNING_APPS", "com.test.app1,TestApp1,com.test.app2")
    assert AtbSysBridge._get_running_apps_token_string() == "com.test.app1,TestApp1,com.test.app2"

    proc = QProcess()
    AtbSysBridge._configure_plan_storage(proc, None)
    env = proc.processEnvironment()
    assert env.contains("ATBSYS_PLAN_HOME")
    assert env.contains("ATBSYS_RUNNING_APPS")
    assert env.value("ATBSYS_RUNNING_APPS") == "com.test.app1,TestApp1,com.test.app2"

    # 2. Mock NSWorkspace via sys.modules when ATBSYS_RUNNING_APPS is unset
    import sys
    monkeypatch.delenv("ATBSYS_RUNNING_APPS", raising=False)
    mock_app1 = MagicMock()
    mock_app1.bundleIdentifier.return_value = "com.apple.dt.Xcode"
    mock_app1.localizedName.return_value = "Xcode"
    mock_app2 = MagicMock()
    mock_app2.bundleIdentifier.return_value = "com.tencent.xinWeChat"
    mock_app2.localizedName.return_value = "WeChat"

    mock_ws = MagicMock()
    mock_ws.runningApplications.return_value = [mock_app1, mock_app2]
    mock_appkit = MagicMock()
    mock_appkit.NSWorkspace.sharedWorkspace.return_value = mock_ws

    monkeypatch.setitem(sys.modules, "AppKit", mock_appkit)
    tokens = AtbSysBridge._get_running_apps_token_string()
    assert "com.apple.dt.Xcode" in tokens
    assert "Xcode" in tokens
    assert "com.tencent.xinWeChat" in tokens
    assert "WeChat" in tokens


def test_clean_panel_sandbox_known_sizes_and_running_states(qapp, tmp_path, monkeypatch):
    """Verify that in sandbox mode items with size_known=True display accurate sizes and Ready status."""
    from atbcmder.core.atbsys.schemas import CleanCategory, CleanItem, CleanScanResult
    from atbcmder.core.i18n import tr
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView

    monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.aitobox.atbcmder")

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view

    p_xcode = str(tmp_path / "xcode_cache")
    p_wechat = str(tmp_path / "wechat_cache")

    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="f" * 48,
        scan_status="complete",
        categories=[
            CleanCategory(id="user_caches", name="User Caches", risk="safe", items=1, size_bytes=1048576, paths=[p_xcode]),
        ],
        total_bytes=1048576,
        items=[
            CleanItem(
                id="item-xcode",
                app_id="com.apple.dt.Xcode",
                app_name="Xcode",
                category_id="user_caches",
                kind="cache",
                path=p_xcode,
                size_bytes=1048576,
                size_known=True,
                eligibility="ready",
                selected=True,
                risk="safe",
            ),
            CleanItem(
                id="item-wechat",
                app_id="com.tencent.xinWeChat",
                app_name="WeChat",
                category_id="user_caches",
                kind="cache",
                path=p_wechat,
                size_bytes=0,
                size_known=False,
                eligibility="kept",
                reason_code="app_running",
                selected=False,
                risk="safe",
            ),
        ],
    )
    panel.load_scan_result(scan)

    # Execute button should be enabled because Xcode is ready and selected
    assert panel.execute_button.isEnabled() is True
    assert "1.0 MB" in panel.total_size_label.text() or "1 MB" in panel.total_size_label.text()

    # Check status and size rendering in category tree
    cat_node = view.model.item(0, 0)
    subgroups = {cat_node.child(r, 0).text(): cat_node.child(r, 0) for r in range(cat_node.rowCount())}
    assert "Xcode" in subgroups
    assert "WeChat" in subgroups

    # Xcode (idle, size_known=True)
    xcode_node = subgroups["Xcode"]
    xcode_leaf = xcode_node.child(0, 0)
    xcode_size = xcode_node.child(0, 1)
    xcode_status = xcode_node.child(0, 2)
    assert xcode_leaf.checkState() == Qt.CheckState.Checked
    assert xcode_size.text() == "1.0 MB"
    assert xcode_status.text() == tr("Ready")

    # WeChat (running, size_known=False)
    wechat_node = subgroups["WeChat"]
    wechat_leaf = wechat_node.child(0, 0)
    wechat_size = wechat_node.child(0, 1)
    wechat_status = wechat_node.child(0, 2)
    assert wechat_leaf.checkState() == Qt.CheckState.Unchecked
    assert wechat_size.text() == tr("Unknown")
    assert wechat_status.text() == tr("Application is running")

    panel.close()


def test_clean_panel_option1_mixed_and_pure_kept_groups(qapp, tmp_path):
    """Verify Display Option 1 group sizes, greyed rows, approximate prefix, and tooltips."""
    from atbcmder.core.atbsys.schemas import CleanItem, CleanScanResult
    from atbcmder.core.i18n import tr
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view
    view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)

    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="m" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=100,
        items=[
            CleanItem(
                id="wc-ready", app_id="com.tencent.xinWeChat", app_name="WeChat",
                category_id="user_caches", kind="cache", path=str(tmp_path / "wc/cache"),
                size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe",
            ),
            CleanItem(
                id="wc-kept", app_id="com.tencent.xinWeChat", app_name="WeChat",
                category_id="user_caches", kind="cache", path=str(tmp_path / "wc/wmpf"),
                size_bytes=2048, size_known=True, eligibility="kept", reason_code="contains_database",
                selected=False, risk="safe",
            ),
            CleanItem(
                id="gem-kept", app_id="com.google.Gemini", app_name="Gemini",
                category_id="user_caches", kind="cache", path=str(tmp_path / "gem/cache"),
                size_bytes=4096, size_known=True, eligibility="kept", reason_code="app_running",
                selected=False, risk="safe",
            ),
            CleanItem(
                id="mix-kept-1", app_id="org.mixed.kept", app_name="MixedKept",
                category_id="user_caches", kind="cache", path=str(tmp_path / "mix/db"),
                size_bytes=1024, size_known=True, eligibility="kept", reason_code="contains_database",
                selected=False, risk="safe",
            ),
            CleanItem(
                id="mix-kept-2", app_id="org.mixed.kept", app_name="MixedKept",
                category_id="user_caches", kind="cache", path=str(tmp_path / "mix/unk"),
                size_bytes=0, size_known=False, eligibility="kept", reason_code="unavailable",
                selected=False, risk="safe",
            ),
            CleanItem(
                id="approx-kept", app_id="org.approx.edge", app_name="EdgeApprox",
                category_id="user_caches", kind="cache", path=str(tmp_path / "edge/cache"),
                size_bytes=8192, size_known=True, size_approximate=True, eligibility="kept",
                reason_code="too_many_files", selected=False, risk="safe",
            ),
            CleanItem(
                id="unk-kept", app_id="org.unk", app_name="AllUnknown",
                category_id="user_caches", kind="cache", path=str(tmp_path / "unk/cache"),
                size_bytes=0, size_known=False, eligibility="kept", reason_code="contains_symlink",
                selected=False, risk="safe",
            ),
        ],
    )
    panel.load_scan_result(scan)

    assert view.selected_bytes() == 100
    assert "100 B" in panel.total_size_label.text()

    rows = {view.model.item(r, 0).text(): r for r in range(view.model.rowCount())}

    # Mixed group: WeChat shows reclaimable 100 B + kept 2.0 KB in Status
    wc_row = rows["WeChat"]
    assert view.model.item(wc_row, 1).text() == "100 B"
    assert view.model.item(wc_row, 2).text() == tr("+%1 kept").replace("%1", "2.0 KB")
    assert tr("Reclaimable: %1\nKept: %2").replace("%1", "100 B").replace("%2", "2.0 KB") in view.model.item(wc_row, 1).toolTip()

    # Pure kept known group: Gemini shows 4.0 KB, greyed, Application is running
    gem_row = rows["Gemini"]
    assert view.model.item(gem_row, 0).isCheckable() is False
    assert view.model.item(gem_row, 1).text() == "4.0 KB"
    assert view.model.item(gem_row, 2).text() == tr("Application is running")
    assert view.model.item(gem_row, 0).foreground() == view.palette().placeholderText()
    assert tr("Kept: %1 (not included in cleanup)").replace("%1", "4.0 KB") in view.model.item(gem_row, 1).toolTip()

    # Pure kept mixed reasons + unknown sibling: MixedKept shows >= 1.0 KB and "Kept"
    mix_row = rows["MixedKept"]
    assert view.model.item(mix_row, 1).text() == "≥ 1.0 KB"
    assert view.model.item(mix_row, 2).text() == tr("Kept")

    # Approximate leaf: EdgeApprox leaf has >= prefix and tooltip
    edge_root = view.model.item(rows["EdgeApprox"], 0)
    edge_sub = edge_root.child(0, 0)
    assert edge_sub.child(0, 1).text() == "≥ 8.0 KB"
    assert tr("Approximate size (partial scan or unreadable subfolders)") in edge_sub.child(0, 1).toolTip()

    # All unknown group: AllUnknown shows Unknown
    unk_row = rows["AllUnknown"]
    assert view.model.item(unk_row, 1).text() == tr("Unknown")
    assert view.model.item(unk_row, 2).text() == tr("Contains symbolic link")

    panel.close()


def test_clean_panel_default_size_descending_and_tiered_sort(qapp, tmp_path):
    """Verify default sort is Size descending with cleanable > kept > Unknown tiers."""
    from atbcmder.core.atbsys.schemas import CleanItem, CleanScanResult
    from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    view = panel.application_view
    header = view.tree.header()
    assert header.sortIndicatorSection() == 1
    assert header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder

    view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="s" * 48,
        scan_status="complete",
        categories=[],
        total_bytes=11264,
        items=[
            CleanItem(
                id="huge-kept", app_id="app.hugekept", app_name="HugeKept",
                category_id="user_caches", kind="cache", path=str(tmp_path / "huge"),
                size_bytes=100 * 1024 * 1024, size_known=True, eligibility="kept",
                reason_code="app_running", selected=False, risk="safe",
            ),
            CleanItem(
                id="small-ready", app_id="app.small", app_name="SmallReady",
                category_id="user_caches", kind="cache", path=str(tmp_path / "small"),
                size_bytes=1024, size_known=True, eligibility="ready", selected=True, risk="safe",
            ),
            CleanItem(
                id="large-ready", app_id="app.large", app_name="LargeReady",
                category_id="user_caches", kind="cache", path=str(tmp_path / "large"),
                size_bytes=10 * 1024, size_known=True, eligibility="ready", selected=True, risk="safe",
            ),
            CleanItem(
                id="unk-kept", app_id="app.unk", app_name="UnknownKept",
                category_id="user_caches", kind="cache", path=str(tmp_path / "unk"),
                size_bytes=0, size_known=False, eligibility="kept",
                reason_code="unavailable", selected=False, risk="safe",
            ),
        ],
    )
    panel.load_scan_result(scan)

    proxy_order = [view.proxy.index(r, 0).data(Qt.ItemDataRole.DisplayRole) for r in range(view.proxy.rowCount())]
    assert proxy_order == ["LargeReady", "SmallReady", "HugeKept", "UnknownKept"]

    # User-selected sort column is preserved across grouping switches
    view.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    view.set_grouping(ApplicationCleanView.GROUP_BY_CATEGORY)
    assert header.sortIndicatorSection() == 0
    assert header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder

    panel.close()


def test_clean_panel_partial_scan_status_and_retranslate(qapp, tmp_path):
    """Verify itemized partial scan status label and retranslate_ui preservation after cleanup."""
    from atbcmder.core.atbsys.schemas import CleanItem, CleanResult, CleanScanResult
    from atbcmder.core.i18n import tr

    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    scan = CleanScanResult(
        type="clean_scan",
        protocol_version=2,
        plan_id="q" * 48,
        scan_status="partial",
        categories=[],
        total_bytes=100,
        items=[
            CleanItem(id="r1", app_id="app.r", app_name="Ready", category_id="user_caches", kind="cache", path=str(tmp_path / "r"), size_bytes=100, size_known=True, eligibility="ready", selected=True, risk="safe"),
            CleanItem(id="p1", app_id="app.p1", app_name="TooMany", category_id="user_caches", kind="cache", path=str(tmp_path / "p1"), size_bytes=500, size_known=True, size_approximate=True, eligibility="kept", reason_code="too_many_files", selected=False, risk="safe"),
            CleanItem(id="p2", app_id="app.p2", app_name="Unavail", category_id="user_caches", kind="cache", path=str(tmp_path / "p2"), size_bytes=0, size_known=False, eligibility="kept", reason_code="unavailable", selected=False, risk="safe"),
        ],
    )
    panel._on_full_scan_completed(scan)
    expected = tr("Scan completed (%1 item(s) could not be fully verified). Select items to clean.").replace("%1", "2")
    assert panel.step_label.text() == expected

    panel.retranslate_ui()
    assert panel.step_label.text() == expected

    panel._on_clean_completed(100, CleanResult(type="clean_done", freed_bytes=100, completed_paths=[str(tmp_path / "r")], status="complete"))
    assert panel.step_label.text() == tr("Cleanup complete!")
    panel.retranslate_ui()
    assert panel.step_label.text() == tr("Cleanup complete!")

    panel.close()


def test_clean_panel_all_new_reason_codes():
    """Verify every refined reason_code maps to its distinct translated label."""
    from atbcmder.core.i18n import tr
    from atbcmder.ui.system_tools.application_clean_view import reason_text

    assert reason_text("contains_database") == tr("Contains database")
    assert reason_text("in_use") == tr("In use by a process")
    assert reason_text("handle_unknown") == tr("Cannot verify if in use")
    assert reason_text("contains_symlink") == tr("Contains symbolic link")
    assert reason_text("too_many_files") == tr("Too many files")
    assert reason_text("unwritable") == tr("No write permission")
    assert reason_text("protected") == tr("Protected data")
    assert reason_text("unmapped_future_code") == tr("Protected data")


def test_clean_panel_kept_size_messages_translated_in_all_catalogs():
    """Verify all 14 new kept-size and reason strings are translated in all 31 .mo catalogs."""
    import gettext
    from pathlib import Path

    messages = (
        "Contains database",
        "In use by a process",
        "Cannot verify if in use",
        "Contains symbolic link",
        "Too many files",
        "No write permission",
        "Kept",
        "+%1 kept",
        "Some items kept",
        "Approximate size (partial scan or unreadable subfolders)",
        "Reclaimable: %1\nKept: %2",
        "Kept: %1 (not included in cleanup)",
        "Scan completed (%1 item(s) could not be fully verified). Select items to clean.",
        "Scan incomplete (limit reached). Select available items to clean.",
    )
    root = Path(__file__).resolve().parents[1]
    catalogs = sorted((root / "src/atbcmder/locale").glob("*/LC_MESSAGES/atbcmder.mo"))
    assert len(catalogs) == 31
    for path in catalogs:
        with path.open("rb") as stream:
            catalog = gettext.GNUTranslations(stream)
        for message in messages:
            assert catalog.gettext(message) != message, f"{path.parents[1].name}: {message}"


