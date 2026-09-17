"""Tests for CleanPanel two-stage system cleaner, execution gating, and MoleBridge integration."""

from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.mole.schemas import CleanCategory
from atbcmder.ui.system_tools.clean_panel import CleanPanel, WhitelistDialog


def test_clean_panel_initial_state(qapp):
    """Verify CleanPanel initial state strictly disables execution before scan."""
    panel = CleanPanel()
    assert panel.execute_button.isEnabled() is False
    assert panel.scan_button.isEnabled() is True
    assert panel.progress_bar.value() == 0
    assert panel.category_table.rowCount() == 0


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

    with patch("atbcmder.core.mole.bridge.MoleBridge.run_clean_execute", return_value=True) as mock_exec,          patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel.execute_button.click()
        mock_exec.assert_called_once_with(["/var/log/a.log", "/var/log/b.log"])

    # Simulate progress updates from MoleBridge
    from atbcmder.core.mole.bridge import MoleBridge
    bridge = MoleBridge.instance()

    bridge.clean_progress.emit(1, 2, 1024)
    assert panel.progress_bar.value() == 50
    assert "1.0 KB" in panel.freed_label.text() or "1 KB" in panel.freed_label.text()

    bridge.clean_completed.emit(2048)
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

    with patch("atbcmder.core.mole.bridge.MoleBridge.run_clean_execute") as mock_exec,          patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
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
    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_clean_panel_whitelist_persistence(qapp, tmp_path):
    """Verify whitelist loads from and persists to ~/.config/mole/whitelist file."""
    whitelist_file = tmp_path / "mole" / "whitelist"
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
    from atbcmder.core.mole.bridge import MoleBridge

    panel = CleanPanel()
    panel.progress_bar.setRange(0, 0)
    panel.progress_bar.setValue(50)

    bridge = MoleBridge.instance()
    bridge.error_occurred.emit("Test disk error")

    assert panel.progress_bar.maximum() == 100
    assert panel.progress_bar.value() == 0
    assert panel.scan_button.isEnabled() is True
    assert "Error: Test disk error" in panel.step_label.text()

