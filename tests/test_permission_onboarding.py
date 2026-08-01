"""Tests for PermissionOnboardingDialog."""
from unittest.mock import patch

from PySide6.QtCore import Qt

from atbcmder.core.i18n import tr
from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_permission_dialog_sandbox_state(mock_get_manager, _mock_sandboxed, qtbot):
    mock_get_manager.return_value.has_access_to.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.windowTitle() == tr("Grant Filesystem Access")
    assert dialog.btn_root is not None
    assert dialog.btn_root.isEnabled()
    assert dialog.btn_fda.isEnabled()
    assert dialog.btn_volumes is not None
    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_root.text() == tr("Grant Access to Root Directory (/)")
    assert dialog.btn_fda.text() == tr("Open Full Disk Access Settings…")
    assert dialog.btn_volumes.text() == tr("Grant Access to External Disks (/Volumes)")


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_permission_dialog_non_sandbox_state(mock_get_manager, _mock_sandboxed, qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_root is None
    assert dialog.btn_volumes is None
    assert dialog.btn_fda.text() == tr("Open Full Disk Access Settings…")
    mock_get_manager.assert_not_called()


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_root_success(mock_get_manager, _mock_sandboxed, qtbot):
    mock_mgr = mock_get_manager.return_value
    mock_mgr.has_access_to.side_effect = lambda path: path == "/"
    mock_mgr.request_access.return_value = True
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    dialog._grant_root()

    assert dialog.btn_root is not None
    assert not dialog.btn_root.isEnabled()
    assert dialog.btn_root.text() == tr("Root Directory Access Granted")
    mock_mgr.request_access.assert_called_once_with("/", dialog)


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_root_failure(mock_get_manager, mock_warning, _mock_sandboxed, qtbot):
    mock_mgr = mock_get_manager.return_value
    mock_mgr.has_access_to.return_value = False
    mock_mgr.request_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    dialog._grant_root()

    assert dialog.btn_root is not None
    assert dialog.btn_root.isEnabled()
    assert dialog.btn_root.text() == tr("Grant Access to Root Directory (/)")
    mock_warning.assert_called_once()


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_success(mock_get_manager, _mock_sandboxed, qtbot):
    mock_mgr = mock_get_manager.return_value
    granted_paths = set()
    mock_mgr.has_access_to.side_effect = lambda path: path in granted_paths
    mock_mgr.request_access.side_effect = lambda path, _dialog: not granted_paths.add(path)
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_volumes is not None
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)

    assert not dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == tr("External Disks Access Granted ✓")
    mock_mgr.request_access.assert_called_once_with("/Volumes", dialog)


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_failure(mock_get_manager, mock_warning, _mock_sandboxed, qtbot):
    mock_mgr = mock_get_manager.return_value
    mock_mgr.has_access_to.return_value = False
    mock_mgr.request_access.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_volumes is not None
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)

    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == tr("Grant Access to External Disks (/Volumes)")
    mock_warning.assert_called_once()


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.open_full_disk_access_settings")
def test_full_disk_access_opens_settings(mock_open, mock_warning, _mock_sandboxed, qtbot):
    mock_open.return_value = True
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    qtbot.mouseClick(dialog.btn_fda, Qt.MouseButton.LeftButton)

    mock_open.assert_called_once_with()
    mock_warning.assert_not_called()


@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.open_full_disk_access_settings")
def test_full_disk_access_warns_when_settings_fail(
    mock_open,
    mock_warning,
    _mock_sandboxed,
    qtbot,
):
    mock_open.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    qtbot.mouseClick(dialog.btn_fda, Qt.MouseButton.LeftButton)

    mock_warning.assert_called_once()
