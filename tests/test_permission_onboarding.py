"""
Tests for PermissionOnboardingDialog.
"""
import pytest
from unittest.mock import patch
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import Qt

from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog
from atbcmder.core.i18n import tr


@patch("atbcmder.ui.permission_onboarding.os.access")
def test_permission_dialog_initial_state(mock_access, qtbot):
    mock_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    assert dialog.windowTitle() == tr("Grant Filesystem Access")
    assert dialog.btn_root.isEnabled()
    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_root.text() == tr("Grant Full Disk Access (/)")
    assert dialog.btn_volumes.text() == tr("Grant Access to External Disks (/Volumes)")


@patch("atbcmder.ui.permission_onboarding.os.access")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_root_success(mock_get_manager, mock_access, qtbot):
    mock_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = True
    mock_access.return_value = True
    
    qtbot.mouseClick(dialog.btn_root, Qt.MouseButton.LeftButton)
    
    assert not dialog.btn_root.isEnabled()
    assert dialog.btn_root.text() == tr("Full Disk Access Granted (/)")
    mock_mgr.request_access.assert_called_once_with("/", dialog)


@patch("atbcmder.ui.permission_onboarding.os.access")
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_root_failure(mock_get_manager, mock_warning, mock_access, qtbot):
    mock_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = False
    
    qtbot.mouseClick(dialog.btn_root, Qt.MouseButton.LeftButton)
    
    assert dialog.btn_root.isEnabled()
    assert dialog.btn_root.text() == tr("Grant Full Disk Access (/)")
    mock_warning.assert_called_once()


@patch("atbcmder.ui.permission_onboarding.os.access")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_success(mock_get_manager, mock_access, qtbot):
    mock_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = True
    mock_access.return_value = True
    
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)
    
    assert not dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == tr("External Disks Access Granted (/Volumes)")
    mock_mgr.request_access.assert_called_once_with("/Volumes", dialog)


@patch("atbcmder.ui.permission_onboarding.os.access")
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_failure(mock_get_manager, mock_warning, mock_access, qtbot):
    mock_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    
    mock_mgr = mock_get_manager.return_value
    mock_mgr.request_access.return_value = False
    
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)
    
    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == tr("Grant Access to External Disks (/Volumes)")
    mock_warning.assert_called_once()

