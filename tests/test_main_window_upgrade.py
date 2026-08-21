"""Tests for main_window upgrade integration (Task 5)."""
from unittest.mock import patch, MagicMock

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_upgrade_action_exists(qapp):
    """MainWindow must expose cmd_CheckForUpdates."""
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    try:
        assert hasattr(win, "cmd_CheckForUpdates"), (
            "MainWindow is missing cmd_CheckForUpdates"
        )
    finally:
        win.close()


def test_cm_check_for_updates_registered(qapp):
    """cm_CheckForUpdates and cm_CheckForUpdate must be registered in the command registry."""
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    try:
        reg = win._cmd_actions  # dict populated by add_act()
        assert "cm_CheckForUpdates" in reg, (
            "cm_CheckForUpdates not found in _actions registry"
        )
        assert "cm_CheckForUpdate" in reg, (
            "cm_CheckForUpdate not found in _actions registry"
        )
        assert hasattr(win, "cmd_CheckForUpdate")
    finally:
        win.close()


def test_cmd_check_for_updates_calls_dialog(qapp):
    """cmd_CheckForUpdates must instantiate and exec CheckUpdateDialog."""
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    try:
        with patch(
            "atbcmder.ui.upgrade_dialog.CheckUpdateDialog"
        ) as MockDlg:
            mock_instance = MagicMock()
            MockDlg.return_value = mock_instance
            # Patch at the call-site import inside cmd_CheckForUpdates
            with patch.dict(
                "sys.modules",
                {"atbcmder.ui.upgrade_dialog": MagicMock(
                    CheckUpdateDialog=MockDlg
                )},
            ):
                win.cmd_CheckForUpdates()
                assert MockDlg.called
                mock_instance.exec.assert_called_once()
    finally:
        win.close()


def test_no_background_update_check_on_startup(qapp):
    """MainWindow startup should not initiate background FetchWorker for update checks."""
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.upgrade_manager.FetchWorker") as MockFetchWorker:
        win = MainWindow()
        try:
            assert not MockFetchWorker.called, "FetchWorker should not be invoked on startup"
        finally:
            win.close()

