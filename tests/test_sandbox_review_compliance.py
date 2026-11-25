"""Tests for Apple App Store review compliance under macOS App Sandbox.

Verifies:
1. Terminal launcher bypasses AppleScript in sandbox (zero sandbox violation logs).
2. Privilege elevation disables AppleScript elevation in sandbox.
3. CleanPanel displays FDA guidance prompt before scan if FDA is missing.
4. UninstallPanel shows FDA banner and uses send_to_trash in sandbox.
"""

from unittest.mock import MagicMock, patch
import time
import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.atbsys.schemas import AppInfo, CleanCategory
from atbcmder.core.elevation import MacOSElevator
from atbcmder.platform.terminal import _open_terminal_macos
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel


def test_terminal_bypasses_applescript_in_sandbox():
    """Verify terminal launcher uses clipboard + directory open under sandbox, avoiding AppleScript and .sh scripts."""
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("atbcmder.platform.terminal._open_terminal_macos_sandbox_clipboard", return_value=True) as mock_sandbox, \
         patch("atbcmder.platform.terminal._open_terminal_macos_tempscript") as mock_temp, \
         patch("subprocess.Popen") as mock_popen:
        ok = _open_terminal_macos("ls -la", "/tmp", "")
        assert ok is True
        mock_sandbox.assert_called_once_with("ls -la", "/tmp", "Terminal")
        mock_temp.assert_not_called()
        mock_popen.assert_not_called()


def test_sandbox_prefill_uses_directory_not_script(tmp_path):
    """Verify sandboxed pre-fill opens the resolved directory directly instead of passing a .sh script."""
    from atbcmder.platform.terminal import open_terminal_and_run

    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.communicate.return_value = (b"", b"")
    with patch("sys.platform", "darwin"), \
         patch("atbcmder.platform.terminal.is_sandboxed", return_value=True), \
         patch("atbcmder.platform.terminal._copy_text_to_clipboard", return_value=True) as mock_copy, \
         patch("atbcmder.platform.terminal.build_prefill_launcher") as mock_build, \
         patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
        ok = open_terminal_and_run("ls -la", str(tmp_path), "", auto_execute=False)
    assert ok is True
    mock_build.assert_not_called()
    mock_copy.assert_called_once_with("ls -la")
    assert mock_popen.call_args[0][0] == ["/usr/bin/open", "-a", "Terminal", str(tmp_path)]


def test_elevation_disabled_in_sandbox():
    """Verify privilege elevation via AppleScript is disabled when sandboxed."""
    elevator = MacOSElevator()
    with patch("atbcmder.core.elevation.is_sandboxed", return_value=True), \
         patch("platform.system", return_value="Darwin"):
        assert elevator.is_available() is False

    with patch("atbcmder.core.elevation.is_sandboxed", return_value=False), \
         patch("platform.system", return_value="Darwin"):
        assert elevator.is_available() is True


def test_clean_panel_prescan_fda_prompt_cancel(qapp):
    """Verify clicking Scan when sandboxed without FDA prompts user; Cancel aborts scan."""
    with patch("atbcmder.ui.system_tools.clean_panel.is_sandboxed", return_value=True), \
         patch("atbcmder.ui.system_tools.clean_panel.has_full_disk_access", return_value=False), \
         patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_clean_scan") as mock_scan:
        panel = CleanPanel()
        assert panel.fda_banner.isHidden() is False

        # Simulate user closing/canceling dialog (clickedButton returns None or Cancel)
        with patch.object(QMessageBox, "exec", return_value=0), \
             patch.object(QMessageBox, "clickedButton", return_value=None):
            panel.start_scan()
            mock_scan.assert_not_called()

        panel.close()


def test_clean_panel_prescan_fda_prompt_open_settings(qapp):
    """Verify selecting Open Settings triggers open_full_disk_access_settings."""
    from PySide6.QtWidgets import QPushButton

    with patch("atbcmder.ui.system_tools.clean_panel.is_sandboxed", return_value=True), \
         patch("atbcmder.ui.system_tools.clean_panel.has_full_disk_access", return_value=False), \
         patch("atbcmder.ui.system_tools.clean_panel.open_full_disk_access_settings") as mock_open_settings, \
         patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_clean_scan") as mock_scan:
        panel = CleanPanel()

        settings_btn = QPushButton("Open System Settings")
        scan_btn = QPushButton("Scan Anyway")
        cancel_btn = QPushButton("Cancel")

        with patch.object(QMessageBox, "exec", return_value=0), \
             patch.object(QMessageBox, "addButton", side_effect=[settings_btn, scan_btn, cancel_btn]), \
             patch.object(QMessageBox, "clickedButton", return_value=settings_btn):
            panel.start_scan()
            mock_open_settings.assert_called_once()
            mock_scan.assert_not_called()

        panel.close()


def test_uninstall_panel_sandbox_banner_and_trash_fallback(qapp, tmp_path):
    """Verify UninstallPanel shows FDA banner and uses send_to_trash when sandboxed."""
    app_file = tmp_path / "FakeApp.app"
    app_file.mkdir()
    info_file = app_file / "Info.plist"
    info_file.write_text("fixture", encoding="utf-8")

    app = AppInfo(
        name="FakeApp",
        bundle_id="com.example.fakeapp",
        version="1.0",
        size_bytes=1024 * 1024,
        path=str(app_file),
    )

    with patch("atbcmder.ui.system_tools.uninstall_panel.is_sandboxed", return_value=True), \
         patch("atbcmder.ui.system_tools.uninstall_panel.has_full_disk_access", return_value=False):
        panel = UninstallPanel()
        assert panel.fda_banner.isHidden() is False

        panel.populate_apps([app])
        panel._selected_app = app
        from atbcmder.core.atbsys.schemas import UninstallPreview
        app_stat, info_stat = app_file.stat(), info_file.stat()
        panel._current_preview = UninstallPreview(
            app=app, plan_id="fixture", expires=int(time.time()) + 1800,
            app_identity=f"{app_stat.st_dev}:{app_stat.st_ino}:{app_stat.st_mtime_ns}",
            info_identity=f"{info_stat.st_dev}:{info_stat.st_ino}:{info_stat.st_mtime_ns}",
            info_path=str(info_file),
        )

        with patch("atbcmder.ui.system_tools.uninstall_panel.send_to_trash") as mock_trash, \
             patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute") as mock_exec:
            panel._execute_uninstall(remnants_only=False)
            if panel._trash_worker is not None:
                assert panel._trash_worker.wait(5000)
                from PySide6.QtWidgets import QApplication
                QApplication.processEvents()
            mock_trash.assert_called_once_with(str(app_file))
            # No remnants -> no bridge execution needed
            mock_exec.assert_not_called()

        panel.close()
