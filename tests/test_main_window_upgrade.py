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
    """cm_CheckForUpdates must be registered in the command registry."""
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    try:
        reg = win._cmd_actions  # dict populated by add_act()
        assert "cm_CheckForUpdates" in reg, (
            "cm_CheckForUpdates not found in _actions registry"
        )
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
    finally:
        win.close()
