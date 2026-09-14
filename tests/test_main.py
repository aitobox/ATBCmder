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


