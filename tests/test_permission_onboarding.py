"""
Tests for PermissionOnboardingDialog.
"""
import pytest
from unittest.mock import patch
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import Qt

from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog


def test_permission_dialog_initial_state(qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    assert dialog.windowTitle() == "Grant Filesystem Access"
    assert dialog.btn_home.isEnabled()
    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_home.text() == "Grant Access to Home (~)"
    assert dialog.btn_volumes.text() == "Grant Access to External Disks (/Volumes)"


@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_home_success(mock_get_manager, qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = True
    
    qtbot.mouseClick(dialog.btn_home, Qt.MouseButton.LeftButton)
    
    assert not dialog.btn_home.isEnabled()
    assert dialog.btn_home.text() == "Home Access Granted"
    mock_mgr.request_access.assert_called_once()
    assert mock_mgr.request_access.call_args[0][0].endswith("brainzhang") or mock_mgr.request_access.call_args[0][0].startswith("/Users/")


@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_home_failure(mock_get_manager, mock_warning, qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = False
    
    qtbot.mouseClick(dialog.btn_home, Qt.MouseButton.LeftButton)
    
    assert dialog.btn_home.isEnabled()
    assert dialog.btn_home.text() == "Grant Access to Home (~)"
    mock_warning.assert_called_once()


@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_success(mock_get_manager, qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = True
    
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)
    
    assert not dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == "External Disks Granted"
    mock_mgr.request_access.assert_called_once_with("/Volumes", dialog)

@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_failure(mock_get_manager, mock_warning, qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = False
    
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)
    
    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == "Grant Access to External Disks (/Volumes)"
    mock_warning.assert_called_once()
