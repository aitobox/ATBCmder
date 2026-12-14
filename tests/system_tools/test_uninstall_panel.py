"""Tests for UninstallPanel app management, remnant discovery, and execution."""

from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.atbsys.schemas import AppInfo, AppRemnant, UninstallPreview
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel
from tests._platform import macos_only


def test_uninstall_panel_initial_state(qapp):
    """Verify initial state of UninstallPanel before loading apps."""
    panel = UninstallPanel()
    assert panel.app_table.model().rowCount() == 0
    assert panel.delete_button.isEnabled() is False
    assert panel.remnants_only_button.isEnabled() is False
    assert panel.refresh_button.isEnabled() is True
    assert panel.search_edit.text() == ""
    assert panel.progress_bar.value() == 0
    assert panel.width() >= 1100
    assert panel.minimumWidth() >= 750


def test_uninstall_panel_load_apps(qapp):
    """Verify loading apps populates the app table with name, version, and size."""
    panel = UninstallPanel()
    apps = [
        AppInfo(
            name="DemoApp",
            bundle_id="com.example.demo",
            version="1.0",
            size_bytes=10000000,
            path="/Applications/DemoApp.app",
        ),
        AppInfo(
            name="AnotherApp",
            bundle_id="org.sample.another",
            version="2.3.1",
            size_bytes=50000000,
            path="/Applications/AnotherApp.app",
        ),
    ]
    panel.populate_apps(apps)
    assert panel.app_table.model().rowCount() == 2

    # Check cell text in table
    assert panel.app_table.item(0, 0).text() == "DemoApp"
    assert panel.app_table.item(0, 1).text() == "1.0"
    assert "MB" in panel.app_table.item(0, 2).text() or panel.app_table.item(0, 2).text() != ""

    assert panel.app_table.item(1, 0).text() == "AnotherApp"
    assert panel.app_table.item(1, 1).text() == "2.3.1"


def test_uninstall_panel_filter_apps(qapp):
    """Verify search filter filters apps by name or bundle ID."""
    panel = UninstallPanel()
    apps = [
        AppInfo(name="Firefox", bundle_id="org.mozilla.firefox", version="120.0", size_bytes=200000000),
        AppInfo(name="Slack", bundle_id="com.tinyspeck.slackmacgap", version="4.35.0", size_bytes=150000000),
        AppInfo(name="Visual Studio Code", bundle_id="com.microsoft.VSCode", version="1.85.0", size_bytes=300000000),
    ]
    panel.populate_apps(apps)

    # Filter by name
    panel.search_edit.setText("slack")
    assert panel.app_table.isRowHidden(0) is True
    assert panel.app_table.isRowHidden(1) is False
    assert panel.app_table.isRowHidden(2) is True

    # Filter by bundle_id
    panel.search_edit.setText("microsoft")
    assert panel.app_table.isRowHidden(0) is True
    assert panel.app_table.isRowHidden(1) is True
    assert panel.app_table.isRowHidden(2) is False

    # Clear filter
    panel.search_edit.setText("")
    assert panel.app_table.isRowHidden(0) is False
    assert panel.app_table.isRowHidden(1) is False
    assert panel.app_table.isRowHidden(2) is False


def test_uninstall_panel_selection_triggers_preview(qapp):
    """Verify selecting an app in the table requests preview via AtbSysBridge."""
    panel = UninstallPanel()
    apps = [
        AppInfo(name="TestApp", bundle_id="com.test.app", version="1.0", size_bytes=1000, path="/Applications/TestApp.app")
    ]
    panel.populate_apps(apps)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_preview", return_value=True) as mock_preview:
        panel.app_table.selectRow(0)
        mock_preview.assert_called_once_with("com.test.app")


def test_uninstall_panel_display_preview(qapp):
    """Verify display_preview updates detail panel, remnants list, and action buttons."""
    panel = UninstallPanel()
    app = AppInfo(name="TestApp", bundle_id="com.test.app", version="1.0", size_bytes=10000, path="/Applications/TestApp.app")
    remnants = [
        AppRemnant(path="/Users/test/Library/Caches/com.test.app", size_bytes=2048, category="Caches", selected=True),
        AppRemnant(path="/Users/test/Library/Preferences/com.test.app.plist", size_bytes=512, category="Preferences"),
    ]
    preview = UninstallPreview(plan_id="fixture", app=app, remnants=remnants, total_bytes=12560)

    panel.display_preview(preview)

    assert panel.detail_name_label.text() == "TestApp"
    assert panel.detail_bundle_label.text() == "com.test.app"
    assert panel.detail_path_label.text() == "/Applications/TestApp.app"
    assert panel.remnants_table.rowCount() == 2
    assert panel.delete_button.isEnabled() is True
    assert panel.remnants_only_button.isEnabled() is True
    assert panel.total_footprint_label.text() != ""


def test_uninstall_panel_delete_confirmation_and_execute(qapp):
    """Verify clicking Delete App & Remnants shows confirmation and executes removal."""
    panel = UninstallPanel()
    app = AppInfo(name="TargetApp", bundle_id="com.target.app", version="1.0", size_bytes=50000, path="/Applications/TargetApp.app")
    preview = UninstallPreview(plan_id="fixture", app=app, remnants=[], total_bytes=50000)
    panel.display_preview(preview)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True) as mock_exec, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel.delete_button.click()
        mock_exec.assert_called_once_with("com.target.app", remnants_only=False, preview=preview)


def test_uninstall_panel_delete_remnants_only(qapp):
    """Verify clicking Delete Remnants Only shows confirmation and executes with remnants_only=True."""
    panel = UninstallPanel()
    app = AppInfo(name="TargetApp", bundle_id="com.target.app", version="1.0", size_bytes=50000, path="/Applications/TargetApp.app")
    preview = UninstallPreview(plan_id="fixture", app=app, remnants=[AppRemnant(path="/Users/test/Caches/com.target.app", size_bytes=100, category="Caches", selected=True)], total_bytes=50100)
    panel.display_preview(preview)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True) as mock_exec, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel.remnants_only_button.click()
        mock_exec.assert_called_once_with("com.target.app", remnants_only=True, preview=preview)


def test_uninstall_panel_execution_cancelled_by_user(qapp):
    """Verify execution is not called if user cancels the confirmation dialog."""
    panel = UninstallPanel()
    app = AppInfo(name="TargetApp", bundle_id="com.target.app", version="1.0", size_bytes=50000, path="/Applications/TargetApp.app")
    preview = UninstallPreview(plan_id="fixture", app=app, remnants=[], total_bytes=50000)
    panel.display_preview(preview)

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute") as mock_exec, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
        panel.delete_button.click()
        assert not mock_exec.called


def test_uninstall_panel_progress_and_completed_signals(qapp):
    """Verify bridge progress and completed signals update UI state."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge

    panel = UninstallPanel()
    app = AppInfo(name="AppToClean", bundle_id="com.app.clean", version="1.0", size_bytes=1000)
    panel.populate_apps([app])
    panel.display_preview(UninstallPreview(plan_id="fixture", app=app, remnants=[], total_bytes=1000))

    bridge = AtbSysBridge.instance()

    # Progress update
    bridge.uninstall_progress.emit("AppToClean", 2, 4)
    assert panel.progress_bar.value() == 50
    assert "2 / 4" in panel.step_label.text()

    # Completion update
    bridge.uninstall_completed.emit("AppToClean", 1000, True)
    assert panel.progress_bar.value() == 100
    assert panel.app_table.rowCount() == 0  # removed from list upon uninstallation
    assert panel.delete_button.isEnabled() is False


def test_uninstall_panel_completed_remnants_only_keeps_app(qapp):
    """Verify that completing remnants_only uninstallation does NOT remove app from table."""
    from atbcmder.core.atbsys.bridge import AtbSysBridge

    panel = UninstallPanel()
    app = AppInfo(name="RetainedApp", bundle_id="com.retained.app", version="2.0", size_bytes=5000)
    panel.populate_apps([app])
    remnant = AppRemnant(path="/tmp/cache", size_bytes=200, category="Caches", selected=True)
    panel.display_preview(UninstallPreview(plan_id="fixture", app=app, remnants=[remnant], total_bytes=5200))

    panel._is_remnants_only = True
    bridge = AtbSysBridge.instance()
    bridge.uninstall_completed.emit("RetainedApp", 200, True)

    assert panel.app_table.rowCount() == 1
    assert panel.app_table.item(0, 0).text() == "RetainedApp"
    assert panel.remnants_table.rowCount() == 0
    assert panel.delete_button.isEnabled() is False  # Consumed plan requires a new preview.
    assert panel.remnants_only_button.isEnabled() is False


def test_uninstall_panel_preview_mismatch_ignored(qapp):
    """Verify that a preview for an app other than the currently selected one is ignored."""
    panel = UninstallPanel()
    app1 = AppInfo(name="App1", bundle_id="com.app1", version="1.0", size_bytes=1000)
    app2 = AppInfo(name="App2", bundle_id="com.app2", version="1.0", size_bytes=2000)
    panel.populate_apps([app1, app2])

    panel._selected_app = app1
    # Emit preview for app2
    preview_other = UninstallPreview(plan_id="fixture", app=app2, remnants=[], total_bytes=2000)
    panel._on_preview_ready(preview_other)

    # detail name should NOT be App2
    assert panel.detail_name_label.text() != "App2"


@macos_only("Uninstall App menu item")
def test_main_window_uninstall_app_menu(qapp):
    """Verify MainWindow has Uninstall App... action in Tools menu and cmd_UninstallApp."""
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    tools_actions = [a.text().replace("&", "") for a in win.tools_menu.actions()]
    assert any("Uninstall App" in a for a in tools_actions)

    with patch.object(win, "_open_uninstall_panel") as mock_open:
        win.cmd_UninstallApp()
        assert mock_open.called
    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_uninstall_panel_app_table_sorting_by_headers(qapp):
    """Verify app_table enables sorting, shows indicator, and sorts name, version, and size accurately."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    panel = UninstallPanel()
    assert panel.app_table.isSortingEnabled() is True
    header = panel.app_table.horizontalHeader()
    assert header.sectionsClickable() is True
    assert header.isSortIndicatorShown() is True

    apps = [
        AppInfo(name="ZetaApp", bundle_id="com.zeta", version="1.10.0", size_bytes=1024 * 1024 * 50),
        AppInfo(name="AlphaApp", bundle_id="com.alpha", version="1.2.0", size_bytes=1024 * 1024 * 1024 * 2),
        AppInfo(name="BetaApp", bundle_id="com.beta", version="2.0.0", size_bytes=1024 * 1024 * 300),
    ]
    panel.populate_apps(apps)
    assert panel.app_table.rowCount() == 3

    # 1. Sort by Application Name (Col 0)
    panel.app_table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["AlphaApp", "BetaApp", "ZetaApp"]

    panel.app_table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["ZetaApp", "BetaApp", "AlphaApp"]

    # 2. Sort by Version (Col 1) - natural semver: 1.2.0 < 1.10.0 < 2.0.0
    panel.app_table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["AlphaApp", "ZetaApp", "BetaApp"]

    panel.app_table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["BetaApp", "ZetaApp", "AlphaApp"]

    # 3. Sort by Size (Col 2) - numeric: 50MB < 300MB < 2GB
    panel.app_table.sortByColumn(2, Qt.SortOrder.AscendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["ZetaApp", "BetaApp", "AlphaApp"]

    # 4. Verify selection on sorted table
    panel.app_table.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    assert panel.app_table.item(0, 0).text() == "AlphaApp"
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_preview", return_value=True) as mock_preview:
        panel.app_table.selectRow(0)  # AlphaApp (2GB)
        mock_preview.assert_called_once_with("com.alpha")

    # 5. Direct mouse click on header
    panel.show()
    pos = QPoint(header.sectionPosition(0) + 10, max(5, header.height() // 2))
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert header.sortIndicatorSection() == 0

    panel.close()

    # 6. Sort by Installed Date (Col 3)
    apps_with_dates = [
        AppInfo(name="ZetaApp", bundle_id="com.zeta", version="1.10.0", size_bytes=100, install_date="2026-05-01"),
        AppInfo(name="AlphaApp", bundle_id="com.alpha", version="1.2.0", size_bytes=200, install_date="2024-01-15"),
        AppInfo(name="BetaApp", bundle_id="com.beta", version="2.0.0", size_bytes=300, install_date="2025-08-20"),
    ]
    panel.populate_apps(apps_with_dates)
    panel.app_table.sortByColumn(3, Qt.SortOrder.AscendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["AlphaApp", "BetaApp", "ZetaApp"]

    panel.app_table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
    assert [panel.app_table.item(r, 0).text() for r in range(3)] == ["ZetaApp", "BetaApp", "AlphaApp"]


