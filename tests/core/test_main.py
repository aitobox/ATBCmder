import sys
from unittest.mock import patch, MagicMock
from atbcmder.main import main


@patch("atbcmder.main.QApplication")
@patch("atbcmder.main.MainWindow")
@patch("atbcmder.main.sys.exit")
@patch("atbcmder.main._initialize_configuration")
@patch("atbcmder.core.i18n")
@patch("atbcmder.core.theme_manager.ThemeManager")
@patch("atbcmder.platform.macos_sandbox.is_sandboxed")
@patch("atbcmder.platform.macos_sandbox.get_bookmark_manager")
@patch("atbcmder.ui.permission_onboarding.PermissionOnboardingDialog")
@patch("atbcmder.ui.utils.get_app_icon", return_value=MagicMock())
def test_main_sandboxed_first_run(
    mock_icon, mock_onboarding, mock_get_bm, mock_is_sandboxed, mock_theme, mock_i18n,
    mock_init_cfg, mock_exit, mock_window, mock_qapp,
):
    # Setup mocks
    mock_is_sandboxed.return_value = True

    mock_cfg = MagicMock()
    # first call for sandbox_first_run_done returns False
    # next calls could be for window/maximized
    mock_cfg.get.side_effect = lambda *args, **kwargs: False if args and args[0] == "sandbox_first_run_done" else kwargs.get("default", None)
    mock_init_cfg.return_value = mock_cfg

    mock_bm = MagicMock()
    mock_get_bm.return_value = mock_bm

    mock_app = MagicMock()
    mock_qapp.return_value = mock_app

    mock_platform = patch("atbcmder.main.sys.platform", "linux")

    with mock_platform:
        # Run main
        main()

    # Assertions
    mock_bm.restore_all.assert_called_once()
    mock_app.aboutToQuit.connect.assert_any_call(mock_bm.stop_all)
    mock_onboarding.assert_called_once_with(mock_window.return_value)
    mock_onboarding.return_value.exec.assert_called_once_with()
    mock_cfg.set.assert_called_once_with("sandbox_first_run_done", True)
    mock_cfg.save.assert_called_once_with()


@patch("atbcmder.main.QApplication")
@patch("atbcmder.main.MainWindow")
@patch("atbcmder.main.sys.exit")
@patch("atbcmder.main._initialize_configuration")
@patch("atbcmder.core.i18n")
@patch("atbcmder.core.theme_manager.ThemeManager")
@patch("atbcmder.platform.macos_sandbox.is_sandboxed")
@patch("atbcmder.platform.macos_sandbox.get_bookmark_manager")
@patch("atbcmder.ui.permission_onboarding.PermissionOnboardingDialog")
@patch("atbcmder.ui.utils.get_app_icon", return_value=MagicMock())
def test_main_sandboxed_not_first_run(
    mock_icon, mock_onboarding, mock_get_bm, mock_is_sandboxed, mock_theme, mock_i18n,
    mock_init_cfg, mock_exit, mock_window, mock_qapp,
):
    mock_is_sandboxed.return_value = True

    mock_cfg = MagicMock()
    mock_cfg.get.side_effect = lambda *args, **kwargs: True if args and args[0] == "sandbox_first_run_done" else kwargs.get("default", None)
    mock_init_cfg.return_value = mock_cfg

    mock_bm = MagicMock()
    mock_get_bm.return_value = mock_bm

    mock_platform = patch("atbcmder.main.sys.platform", "linux")

    with mock_platform:
        main()

    mock_bm.restore_all.assert_called_once()
    mock_onboarding.assert_not_called()
    mock_cfg.set.assert_not_called()
    mock_cfg.save.assert_not_called()


@patch("atbcmder.main.QApplication")
@patch("atbcmder.main.MainWindow")
@patch("atbcmder.main.sys.exit")
@patch("atbcmder.main._initialize_configuration")
@patch("atbcmder.core.i18n")
@patch("atbcmder.core.theme_manager.ThemeManager")
@patch("atbcmder.platform.macos_sandbox.is_sandboxed")
@patch("atbcmder.platform.macos_sandbox.get_bookmark_manager")
@patch("atbcmder.ui.permission_onboarding.PermissionOnboardingDialog")
@patch("atbcmder.ui.utils.get_app_icon", return_value=MagicMock())
def test_main_not_sandboxed(
    mock_icon, mock_onboarding, mock_get_bm, mock_is_sandboxed, mock_theme, mock_i18n,
    mock_init_cfg, mock_exit, mock_window, mock_qapp,
):
    mock_is_sandboxed.return_value = False
    mock_cfg = MagicMock()
    mock_init_cfg.return_value = mock_cfg

    mock_platform = patch("atbcmder.main.sys.platform", "linux")

    with mock_platform:
        main()

    mock_get_bm.assert_not_called()
    mock_onboarding.assert_not_called()


@patch("atbcmder.main.QApplication")
@patch("atbcmder.main.MainWindow")
@patch("atbcmder.main.sys.exit")
@patch("atbcmder.main._initialize_configuration")
@patch("atbcmder.core.i18n")
@patch("atbcmder.core.theme_manager.ThemeManager")
@patch("atbcmder.platform.macos_sandbox.is_sandboxed", return_value=False)
@patch("atbcmder.ui.utils.get_app_icon", return_value=MagicMock())
@patch("atbcmder.core.license_service.get_license_service")
@patch("atbcmder.main.QTimer.singleShot")
def test_main_launch_expired_trial_triggers_paywall_timer(
    mock_timer, mock_get_lic_svc, mock_icon, mock_is_sandboxed, mock_theme,
    mock_i18n, mock_init_cfg, mock_exit, mock_window, mock_qapp,
):
    from atbcmder.core.license_service import LicenseState
    mock_svc = MagicMock()
    mock_svc.check.return_value = LicenseState.TRIAL_EXPIRED
    mock_get_lic_svc.return_value = mock_svc
    mock_cfg = MagicMock()
    mock_init_cfg.return_value = mock_cfg

    with patch("atbcmder.main.sys.platform", "linux"):
        main()

    mock_svc.check.assert_called_once()
    calls = mock_timer.call_args_list
    assert any(c[0][0] == 600 for c in calls)
    paywall_callback = next(c[0][1] for c in calls if c[0][0] == 600)
    with patch("atbcmder.ui.paywall_dialog.PaywallDialog") as mock_paywall_cls:
        paywall_callback()
        mock_paywall_cls.assert_called_once_with(mock_window.return_value)
        mock_paywall_cls.return_value.show.assert_called_once()


@patch("atbcmder.main.QApplication")
@patch("atbcmder.main.MainWindow")
@patch("atbcmder.main.sys.exit")
@patch("atbcmder.main._initialize_configuration")
@patch("atbcmder.core.i18n")
@patch("atbcmder.core.theme_manager.ThemeManager")
@patch("atbcmder.platform.macos_sandbox.is_sandboxed", return_value=False)
@patch("atbcmder.ui.utils.get_app_icon", return_value=MagicMock())
@patch("atbcmder.core.license_service.get_license_service")
def test_main_launch_unknown_state_refreshes(
    mock_get_lic_svc, mock_icon, mock_is_sandboxed, mock_theme,
    mock_i18n, mock_init_cfg, mock_exit, mock_window, mock_qapp,
):
    from atbcmder.core.license_service import LicenseState
    mock_svc = MagicMock()
    mock_svc.check.return_value = LicenseState.UNKNOWN
    mock_get_lic_svc.return_value = mock_svc
    mock_cfg = MagicMock()
    mock_init_cfg.return_value = mock_cfg

    with patch("atbcmder.main.sys.platform", "linux"):
        main()

    mock_svc.check.assert_called_once()
    mock_svc.refresh.assert_called_once()


def test_configure_application_icon_darwin_bundle_and_standalone(tmp_path, monkeypatch):
    """Verify _configure_application_icon on macOS sets NSImage without NameError."""
    from atbcmder.main import _configure_application_icon

    bundle_exec = tmp_path / "ATBCmder.app" / "Contents" / "MacOS" / "run_atbcmder"
    bundle_exec.parent.mkdir(parents=True)
    bundle_exec.write_text("", encoding="utf-8")
    (tmp_path / "ATBCmder.app" / "Contents" / "Info.plist").write_text("<plist/>", encoding="utf-8")
    icns_file = tmp_path / "ATBCmder.app" / "Contents" / "Resources" / "AppIcon.icns"
    icns_file.parent.mkdir(parents=True)
    icns_file.write_bytes(b"icns")

    monkeypatch.setattr("atbcmder.main.sys.platform", "darwin")
    monkeypatch.setattr("atbcmder.main.sys.executable", str(bundle_exec))

    mock_app = MagicMock()
    mock_nsapp = MagicMock()
    mock_nsimg_instance = MagicMock()
    huge, large, small = (MagicMock(**{"pixelsWide.return_value": px}) for px in (1024, 512, 16))
    mock_nsimg_instance.representations.return_value = [huge, large, small]
    mock_nsimage_cls = MagicMock()
    mock_nsimage_cls.alloc.return_value.initWithContentsOfFile_.return_value = mock_nsimg_instance
    mock_nsapp_cls = MagicMock()
    mock_nsapp_cls.sharedApplication.return_value = mock_nsapp

    fake_appkit = MagicMock(NSApplication=mock_nsapp_cls, NSImage=mock_nsimage_cls)
    with (
        patch.dict(sys.modules, {"AppKit": fake_appkit}),
        patch("atbcmder.ui.utils.get_app_icon_path", return_value=icns_file),
        patch("atbcmder.ui.utils.get_app_icon", return_value=MagicMock(isNull=lambda: False)),
    ):
        _configure_application_icon(mock_app)

    mock_nsimage_cls.alloc.return_value.initWithContentsOfFile_.assert_called_once_with(str(icns_file))
    mock_nsimg_instance.removeRepresentation_.assert_called_once_with(huge)
    mock_nsapp.setApplicationIconImage_.assert_called_once_with(mock_nsimg_instance)
    mock_app.setWindowIcon.assert_not_called()


