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
def test_grant_volumes_chains_home_and_covers_subfolders(mock_get_manager, _mock_sandboxed, _no_fda, qtbot):
    """Clicking btn_volumes grants /Volumes and chains Home (~) so subfolders like ~/Desktop are covered."""
    import os
    from atbcmder.utils.path_utils import real_home

    home = real_home()
    desktop = os.path.join(home, "Desktop")

    mock_mgr = mock_get_manager.return_value
    granted_paths = set()
    mock_mgr.has_access_to.side_effect = lambda path: any(
        os.path.commonpath((os.path.abspath(path), os.path.abspath(g))) == os.path.abspath(g)
        for g in granted_paths
    )
    mock_mgr.request_access.side_effect = lambda path, _dialog: not granted_paths.add(path)

    dialog = PermissionOnboardingDialog(target_path=desktop)
    qtbot.addWidget(dialog)

    # Subfolder inside ~ is promoted to real_home(), so no redundant narrow btn_target is shown
    assert dialog.btn_target is None
    assert dialog.btn_volumes is not None

    received = []
    dialog.access_granted.connect(received.append)
    qtbot.mouseClick(dialog.btn_volumes, Qt.MouseButton.LeftButton)

    assert not dialog.btn_volumes.isEnabled()
    assert dialog.btn_volumes.text() == tr("External Disks Access Granted ✓")
    assert received == ["/Volumes", home]


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=True)
@patch("atbcmder.ui.permission_onboarding.get_bookmark_manager")
def test_grant_volumes_success_emits_signal(mock_get_manager, _mock_sandboxed, _no_fda, qtbot):
    """Successful /Volumes grant emits access_granted signal for /Volumes and Home (~)."""
    from atbcmder.utils.path_utils import real_home

    home = real_home()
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
    assert received == ["/Volumes", home]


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


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.is_sandboxed", return_value=False)
@patch("atbcmder.ui.permission_onboarding.relaunch_app")
def test_fda_polling_triggers_restart_flow(mock_relaunch, _mock_sandboxed, _no_fda, qtbot):
    """When FDA is granted while dialog is open, restart button shows and timer triggers."""
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_restart.isVisible() is False
    assert dialog.btn_fda.isEnabled() is True

    # Simulate FDA turning True in the background
    with patch("atbcmder.ui.permission_onboarding.has_full_disk_access", return_value=True):
        dialog._update_button_states()

    assert dialog._fda_granted is True
    assert dialog.btn_fda.isEnabled() is False
    assert dialog.btn_fda.text() == tr("Full Disk Access Granted ✓")
    assert not dialog.btn_restart.isHidden()

    # Must NOT automatically restart without user confirmation
    mock_relaunch.assert_not_called()

    # Clicking the manual Restart button triggers relaunch_app
    qtbot.mouseClick(dialog.btn_restart, Qt.MouseButton.LeftButton)
    mock_relaunch.assert_called_once()


def test_dialog_exec_exits_on_close(qtbot):
    """Custom exec() must return clean result code when accepted."""
    from PySide6.QtCore import QTimer

    with patch("atbcmder.ui.permission_onboarding.has_full_disk_access", return_value=False):
        dialog = PermissionOnboardingDialog()
        qtbot.addWidget(dialog)

        # Trigger accept after 50ms
        QTimer.singleShot(50, dialog.accept)
        result = dialog.exec()
        assert result == 1  # QDialog.Accepted


def test_relaunch_app_packaged_bundle():
    """relaunch_app uses /usr/bin/open -n when bundle exists."""
    import sys
    from pathlib import Path
    from unittest.mock import MagicMock, patch
    from atbcmder.platform.macos import relaunch_app

    mock_bundle = MagicMock(spec=Path)
    mock_bundle.exists.return_value = True
    mock_bundle.__str__.return_value = "/Applications/ATBCmder.app"
    with (
        patch("atbcmder.platform.macos_drag_grant.get_app_bundle_path", return_value=mock_bundle),
        patch.object(sys, "platform", "darwin"),
        patch("subprocess.Popen") as mock_popen,
        patch("PySide6.QtWidgets.QApplication.instance") as mock_app,
        patch("sys.exit") as mock_exit,
    ):
        mock_app.return_value = MagicMock()
        relaunch_app()
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        assert "/usr/bin/open" in args[2]
        mock_exit.assert_called_once_with(0)


def test_permission_dialog_i18n_multilingual():
    """Verify that all strings in permission onboarding and drag panel are translated in multiple languages."""
    from atbcmder.core import i18n

    keys = [
        "Drag Icon to Grant Full Disk Access…",
        "Opens a floating panel with the ATBCmder icon.\nDrag the icon into the Full Disk Access list in System Settings\nto grant permission without clicking [+].",
        "Full Disk Access Granted ✓",
        "Grant Access to Home Directory (~)",
        "Recommended: Unlocks your entire Home folder (Desktop, Downloads, Documents, Pictures, etc.) in one click!",
        "Home Directory Access Granted ✓",
        "<i>✓ Full Disk Access is already granted. If ATBCmder still cannot read some folders, try quitting and restarting the app.</i>",
        "<i>Full Disk Access is a macOS permission for protected user data. After enabling it in System Settings, <b>quit and relaunch ATBCmder</b> for the permission to take effect.</i>",
        "Restart ATBCmder Now",
        "<i>✓ Full Disk Access granted! Please restart ATBCmder for changes to take full effect.</i>",
        "Grant Full Disk Access",
        "Drag “ATBCmder” into the list\nabove to complete authorization",
        "Drag anywhere to authorize",
    ]
    for lang in ["zh_CN", "zh_TW", "de", "fr", "ja", "es", "ru", "ar"]:
        i18n.setup(language=lang)
        for key in keys:
            translated = i18n.tr(key)
            assert translated != key, f"Missing translation for [{lang}]: {key}"


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.DragToGrantPanel.is_supported", return_value=True)
def test_redundant_fda_button_hidden_when_drag_supported(_mock_supported, _no_fda, qtbot):
    """When drag panel is supported, btn_drag is shown and redundant btn_fda is hidden."""
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_drag is not None
    assert not dialog.btn_drag.isHidden()
    assert dialog.btn_drag.text() == tr("Drag Icon to Grant Full Disk Access…")
    assert dialog.btn_fda.isHidden() is True


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.DragToGrantPanel.is_supported", return_value=False)
def test_fda_button_visible_fallback_when_drag_not_supported(_mock_supported, _no_fda, qtbot):
    """When drag panel is NOT supported, btn_drag is None and btn_fda remains visible as fallback."""
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_drag is None
    assert dialog.btn_fda.isHidden() is False
    assert dialog.btn_fda.text() == tr("Open Full Disk Access Settings…")


@_HAS_FDA
@patch("atbcmder.ui.permission_onboarding.DragToGrantPanel.is_supported", return_value=True)
def test_btn_drag_shows_granted_when_fda_already_active(_mock_supported, _has_fda, qtbot):
    """When FDA is already active, btn_drag displays Granted and is disabled, while btn_fda is hidden."""
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)

    assert dialog.btn_drag is not None
    assert dialog.btn_drag.text() == tr("Full Disk Access Granted ✓")
    assert not dialog.btn_drag.isEnabled()
    assert dialog.btn_fda.isHidden() is True


@_NO_FDA
@patch("atbcmder.ui.permission_onboarding.DragToGrantPanel.is_supported", return_value=True)
@patch("atbcmder.ui.permission_onboarding.open_full_disk_access_settings", return_value=True)
@patch("atbcmder.ui.permission_onboarding.DragToGrantPanel.show")
def test_show_drag_panel_fallback_when_panel_fails_to_show(
    mock_show, _mock_open, _mock_supported, _no_fda, qtbot
):
    """If DragToGrantPanel fails to show, dialog stays visible and btn_fda unhides as fallback."""
    dialog = PermissionOnboardingDialog()
    qtbot.addWidget(dialog)
    dialog.show()

    # Initially btn_fda is hidden
    assert dialog.btn_fda.isHidden() is True

    # Call _show_drag_panel; DragToGrantPanel.show() does not set _showing to True
    dialog._show_drag_panel()

    # Fallback should activate: btn_fda is unhidden and dialog is not hidden
    assert dialog.btn_fda.isHidden() is False
    assert dialog.isHidden() is False




