"""Tests for PermissionOnboardingDialog."""
from unittest.mock import patch

from PySide6.QtCore import Qt

from atbcmder.core.i18n import tr
from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog


# ---------------------------------------------------------------------------
# Helpers: always mock has_full_disk_access to False unless testing FDA path
# ---------------------------------------------------------------------------

_NO_FDA = patch("atbcmder.ui.permission_onboarding.has_full_disk_access", return_value=False)
_HAS_FDA = patch("atbcmder.ui.permission_onboarding.has_full_disk_access", return_value=True)


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_permission_dialog_sandbox_state(mock_get_manager, _mock_sandboxed, _no_fda, qtbot):
    mock_get_manager.return_value.has_access_to.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.windowTitle() == tr("Grant Filesystem Access")
    # btn_root has been removed (Guideline 2.4.5v — no root/admin access requests)
    assert not hasattr(dialog, "btn_root")
    assert dialog.btn_fda.isEnabled()
    assert dialog.btn_volumes is not None
    assert dialog.btn_volumes.isEnabled()
    assert dialog.btn_fda.text() == tr("Open Full Disk Access Settings…")
    assert dialog.btn_volumes.text() == tr("Grant Access to External Disks (/Volumes)")


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_permission_dialog_non_sandbox_state(mock_get_manager, _mock_sandboxed, _no_fda, qtbot):
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert not hasattr(dialog, "btn_root")
    assert dialog.btn_volumes is None
    assert dialog.btn_fda.text() == tr("Open Full Disk Access Settings…")
    mock_get_manager.assert_not_called()


@_HAS_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_permission_dialog_fda_already_granted(mock_get_manager, _mock_sandboxed, _has_fda, qtbot):
    """When FDA is already active, btn_fda should show Granted and be disabled."""
    mock_get_manager.return_value.has_access_to.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_fda.text() == tr("Full Disk Access Granted ✓")
    assert not dialog.btn_fda.isEnabled()


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_success_emits_signal(mock_get_manager, _mock_sandboxed, _no_fda, qtbot):
    """Successful /Volumes grant emits access_granted signal."""
    mock_mgr = mock_get_manager.return_value
    granted_paths = set()
    mock_mgr.has_access_to.side_effect = lambda path: path in granted_paths
    mock_mgr.request_access.side_effect = lambda path, _dialog: not granted_paths.add(path)

    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    received = []
    dialog.access_granted.connect(received.append)

    assert dialog.btn_volumes is not None
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)

    assert not dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == tr("External Disks Access Granted ✓")
    mock_mgr.request_access.assert_called_once_with("/Volumes", dialog)
    assert received == ["/Volumes"]


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_failure(mock_get_manager, mock_warning, _mock_sandboxed, _no_fda, qtbot):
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


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_no_signal_on_failure(mock_get_manager, _mock_sandboxed, _no_fda, qtbot):
    """access_granted signal must NOT be emitted when grant fails."""
    mock_mgr = mock_get_manager.return_value
    mock_mgr.has_access_to.return_value = False
    mock_mgr.request_access.return_value = False

    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    received = []
    dialog.access_granted.connect(received.append)
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)

    assert received == []


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.information")
@patch("atbcmder.ui.permission_onboarding.open_full_disk_access_settings")
def test_full_disk_access_opens_settings(mock_open, mock_info, _mock_sandboxed, _no_fda, qtbot):
    mock_open.return_value = True
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    qtbot.mouseClick(dialog.btn_fda, Qt.MouseButton.LeftButton)

    mock_open.assert_called_once_with()
    # Step-by-step guide shown via QMessageBox.information (not warning)
    mock_info.assert_called_once()


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.QMessageBox.warning")
@patch("atbcmder.ui.permission_onboarding.open_full_disk_access_settings")
def test_full_disk_access_warns_when_settings_fail(
    mock_open,
    mock_warning,
    _mock_sandboxed,
    _no_fda,
    qtbot,
):
    mock_open.return_value = False
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    qtbot.mouseClick(dialog.btn_fda, Qt.MouseButton.LeftButton)

    mock_warning.assert_called_once()
