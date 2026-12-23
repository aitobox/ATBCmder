"""Tests for PaywallDialog UI component."""
from __future__ import annotations

import os

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.core.license_service import (
    LicenseService,
    LicenseState,
    reset_license_service,
)
from atbcmder.ui.paywall_dialog import PaywallDialog


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if not app:
        app = QApplication([])
    return app


from atbcmder.platform.capabilities import feature_available as _REAL_FEATURE_AVAILABLE  # noqa: E402


def _pretend_platform(monkeypatch, platform_name: str) -> None:
    """Answer every capability check as *platform_name* would, whatever the host OS."""
    from atbcmder.core import license_service
    from atbcmder.platform import capabilities

    real = _REAL_FEATURE_AVAILABLE
    monkeypatch.setattr(
        capabilities, "feature_available",
        lambda feature, **kw: real(feature, **{**kw, "platform_name": platform_name}),
    )
    monkeypatch.setattr(license_service, "_is_linux", lambda: platform_name.startswith("linux"))


@pytest.fixture(autouse=True)
def _macos_storekit(monkeypatch):
    """The paywall, badge and About tests describe the macOS (StoreKit) edition."""
    _pretend_platform(monkeypatch, "darwin")


@pytest.fixture(autouse=True)
def _reset_license_singleton():
    """Ensure each test gets a fresh LicenseService singleton."""
    reset_license_service()
    yield
    reset_license_service()
    os.environ.pop('ATB_LICENSE_MOCK', None)
    os.environ.pop('ATB_TRIAL_DAYS_MOCK', None)


def test_paywall_dialog_creation(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    assert dialog.windowTitle() != ""
    assert dialog.purchase_button is not None
    assert dialog.restore_button is not None
    assert dialog.later_button is not None


def test_paywall_shows_active_trial_info(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "25")
    dialog = PaywallDialog()
    assert "25" in dialog.info_label.text()


def test_paywall_shows_expired_info(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    # Should contain expired-related text, not a day count
    assert "expired" in dialog.info_label.text().lower()


def test_paywall_buttons_disabled_during_loading(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    dialog._set_loading(True)
    assert not dialog.purchase_button.isEnabled()
    assert not dialog.restore_button.isEnabled()
    assert not dialog.later_button.isEnabled()
    assert not dialog.progress_bar.isHidden()

    dialog._set_loading(False)
    assert dialog.purchase_button.isEnabled()
    assert dialog.restore_button.isEnabled()
    assert dialog.later_button.isEnabled()
    assert dialog.progress_bar.isHidden()


def test_paywall_purchase_complete_error_shows_status(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    dialog._on_purchase_complete(False, "Payment cancelled")
    assert not dialog.status_label.isHidden()
    assert "Payment cancelled" in dialog.status_label.text()


def test_paywall_purchase_complete_error_default_message(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    dialog._on_purchase_complete(False, None)
    assert not dialog.status_label.isHidden()
    assert dialog.status_label.text() != ""


def test_paywall_state_changed_to_licensed_accepts(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    accepted = []
    dialog.accepted.connect(lambda: accepted.append(True))
    dialog._on_state_changed(LicenseState.LICENSED)
    # Dialog should have been accepted
    assert len(accepted) == 1


def test_paywall_progress_bar_hidden_by_default(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    assert dialog.progress_bar.isHidden()


def test_paywall_status_label_hidden_by_default(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    assert dialog.status_label.isHidden()


def test_paywall_has_correct_window_title(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    assert "ATBCmder" in dialog.windowTitle()


def test_paywall_dialog_fixed_width(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    assert dialog.minimumWidth() == 560
    assert dialog.maximumWidth() == 560
    assert dialog.minimumHeight() >= 340


def test_paywall_done_disconnects_state_changed(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_EXPIRED")
    dialog = PaywallDialog()
    accepted = []
    dialog.accepted.connect(lambda: accepted.append(True))
    dialog.done(0)

    # Emitting state_changed should no longer trigger dialog.accept
    dialog.service.state_changed.emit(LicenseState.LICENSED)
    assert len(accepted) == 0


def test_paywall_dialog_when_already_licensed(qapp, monkeypatch):
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    dialog = PaywallDialog()
    assert dialog.purchase_button.isHidden()
    assert "lifetime" in dialog.info_label.text().lower()
    assert dialog.later_button.text() != ""


def test_main_window_toolbar_badge_visibility(qapp, qtbot, monkeypatch, tmp_path):
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")
    monkeypatch.setenv("ATB_LICENSE_MOCK", "UNKNOWN")
    win = MainWindow()
    qtbot.addWidget(win)
    win.resize(1440, 800)
    win.show()
    qtbot.waitUntil(win.isVisible)
    assert win.statusBar().isHidden()
    assert win._license_badge.isHidden()

    win._update_license_badge(LicenseState.TRIAL_ACTIVE)
    qtbot.waitUntil(win._license_badge.isVisible)
    assert "Trial:" in win._license_badge.text()

    win._update_license_badge(LicenseState.TRIAL_EXPIRED)
    qtbot.waitUntil(win._license_badge.isVisible)
    assert "Trial Expired" in win._license_badge.text()

    win._update_license_badge(LicenseState.LICENSED)
    qtbot.waitUntil(win._license_badge.isVisible)
    assert "Pro" in win._license_badge.text()

    win._update_license_badge(LicenseState.UNKNOWN)
    assert win._license_badge.isHidden()


# The retired "light"/"dark" themes are now the stylish theme, so classic is the only other one.
@pytest.mark.parametrize("theme", ["classic"])
@pytest.mark.parametrize("state,normal,hover", [
    ("LICENSED", "#d1fae5", "#a7f3d0"),
    ("TRIAL_ACTIVE", "#fef3c7", "#fde68a"),
    ("TRIAL_EXPIRED", "#fee2e2", "#fecaca"),
])
def test_license_badge_decoration_is_painted_in_other_themes(qapp, qtbot, monkeypatch, tmp_path,
                                                            theme, state, normal, hover):
    """The migrated QToolButton must still paint each status and hover fill."""
    from PySide6.QtCore import QPoint
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")
    monkeypatch.setenv("ATB_LICENSE_MOCK", state)
    ThemeManager.instance().apply(theme)
    win = MainWindow()
    qtbot.addWidget(win)
    win.resize(1920, 800)
    win.show()
    badge = win._license_badge
    qtbot.waitUntil(badge.isVisible)
    badge.clearFocus()
    qtbot.mouseMove(win.main_toolbar, QPoint(1, 1))
    qapp.processEvents()

    def fill() -> str:
        image = badge.grab().toImage()
        scale = image.devicePixelRatio()
        return image.pixelColor(round(image.width() / 2), round(3 * scale)).name()

    assert fill() == normal
    qtbot.mouseMove(badge, badge.rect().center())
    qtbot.waitUntil(lambda: fill() == hover)


@pytest.mark.parametrize("theme,custom_size", [
    ("stylish", False),
    ("stylish", True),
    ("classic", False),
])
def test_license_badge_has_right_margin_when_toolbar_not_overflowing(
    qapp, qtbot, monkeypatch, tmp_path, theme, custom_size
):
    """When maximized / non-overflowing, the Pro badge keeps a trailing right margin."""
    from atbcmder.core.config import Config
    from atbcmder.core.license_service import reset_license_service
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.core.theme_metrics import space
    from atbcmder.ui.main_window import MainWindow

    cfg = Config()
    orig_theme = ThemeManager.instance().get_theme()
    orig_custom = cfg.get("toolbar", "custom_size_set", default=False)
    orig_icon = cfg.get("toolbar", "icon_size", default=28)
    orig_bar = cfg.get("toolbar", "bar_size", default=42)

    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    reset_license_service()

    try:
        cfg.set("toolbar", "custom_size_set", custom_size)
        if custom_size:
            cfg.set("toolbar", "icon_size", 24)
            cfg.set("toolbar", "bar_size", 40)
        ThemeManager.instance().apply(theme)

        win = MainWindow()
        qtbot.addWidget(win)
        win.resize(1920, 800)
        win.show()
        qtbot.waitUntil(win._license_badge.isVisible)
        for _ in range(5):
            qapp.processEvents()
        win._toolbar_overflow.update()
        qapp.processEvents()

        tb = win.main_toolbar
        badge = win._license_badge
        assert badge.isVisible()
        assert not win._toolbar_overflow.overflow_button.isVisible()
        right_gap = tb.width() - (badge.x() + badge.width())
        assert right_gap == space("md")
        if theme == "stylish" and not custom_size:
            assert tb.height() == 50

        # Switching themes must not accumulate extra margins.
        if theme == "stylish" and not custom_size:
            ThemeManager.instance().apply("classic")
            qapp.processEvents()
            win._toolbar_overflow.update()
            qapp.processEvents()
            assert tb.width() - (badge.x() + badge.width()) == space("md")

            ThemeManager.instance().apply("stylish")
            qapp.processEvents()
            win._toolbar_overflow.update()
            qapp.processEvents()
            assert tb.width() - (badge.x() + badge.width()) == space("md")
            assert tb.height() == 50

            # Switching from default to custom size at runtime keeps the 8 px gap.
            cfg.set("toolbar", "custom_size_set", True)
            cfg.set("toolbar", "icon_size", 24)
            cfg.set("toolbar", "bar_size", 40)
            win.apply_toolbar_appearance()
            qapp.processEvents()
            win._toolbar_overflow.update()
            qapp.processEvents()
            assert tb.width() - (badge.x() + badge.width()) == space("md")
    finally:
        cfg.set("toolbar", "custom_size_set", orig_custom)
        cfg.set("toolbar", "icon_size", orig_icon)
        cfg.set("toolbar", "bar_size", orig_bar)
        ThemeManager.instance().apply(orig_theme)
        reset_license_service()


def test_main_window_toolbar_badge_position_and_click(qapp, monkeypatch):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.license_service import reset_license_service

    reset_license_service()
    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "30")
    win = MainWindow()
    win.resize(1920, 800)
    win.show()
    qapp.processEvents()

    assert not win._license_badge.isHidden()
    assert "Trial: 30 days" in win._license_badge.text()
    # Ensure badge is anchored to the right side of the toolbar
    badge_x = win._license_badge.x()
    tb_w = win.main_toolbar.width()
    assert badge_x > tb_w - 200
    assert win._license_badge.y() >= 0

    # Test click triggers _open_paywall_dialog
    opened = []
    win._open_paywall_dialog = lambda: opened.append(True)
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    QTest.mouseClick(win._license_badge, Qt.MouseButton.LeftButton)
    assert opened == [True]
    win.close()


def test_main_window_toolbar_badge_i18n(qapp, monkeypatch):
    from atbcmder.core import i18n
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "15")

    orig_lang = i18n.detect_system_language()
    try:
        i18n.change_language("en")
        win = MainWindow()
        win.show()
        qapp.processEvents()
        assert "Trial: 15 days" in win._license_badge.text()
        assert win._license_badge.toolTip() == "Trial Period — Click to buy or manage license"

        i18n.change_language("zh_CN")
        win.retranslate_ui()
        assert "试用期：15 天" in win._license_badge.text()
        assert win._license_badge.toolTip() == "试用期 — 点击购买或管理授权"

        i18n.change_language("zh_TW")
        win.retranslate_ui()
        assert "試用期：15 天" in win._license_badge.text()
        assert win._license_badge.toolTip() == "試用期 — 點擊購買或管理授權"
        win.close()
    finally:
        i18n.change_language(orig_lang)




def test_about_dialog_license_display(qapp, monkeypatch):
    from atbcmder.ui.dialogs import AboutDialog

    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "42")
    dlg = AboutDialog()
    assert "42" in dlg.license_label.text()
    assert not dlg.buy_btn.isHidden()

    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    dlg._update_license_info()
    assert "Pro" in dlg.license_label.text()
    assert dlg.buy_btn.isHidden()


def test_about_dialog_license_i18n(qapp, monkeypatch):
    from atbcmder.core import i18n
    from atbcmder.ui.dialogs import AboutDialog

    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "25")
    orig_lang = i18n.detect_system_language()
    try:
        i18n.change_language("zh_CN")
        dlg = AboutDialog()
        assert "试用期（剩余 25 天）" in dlg.license_label.text()
        assert dlg.buy_btn.text() == "购买 Pro..."
        assert dlg.buy_btn.toolTip() == "点击升级或管理 ATBCmder Pro 授权"

        monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
        dlg._update_license_info()
        assert "ATBCmder Pro（终身）" in dlg.license_label.text()
        assert dlg.buy_btn.isHidden()
    finally:
        i18n.change_language(orig_lang)



def test_paywall_dialog_retranslate_ui(qapp, monkeypatch):
    from atbcmder.core import i18n
    from atbcmder.ui.paywall_dialog import PaywallDialog

    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "60")

    orig_lang = i18n.detect_system_language()
    try:
        i18n.change_language("en")
        dlg = PaywallDialog()
        assert dlg.windowTitle() == "Upgrade to ATBCmder Pro"
        assert dlg.restore_button.text() == "Restore Purchases"
        assert dlg.purchase_button.text() == "Buy Lifetime License"

        i18n.change_language("zh_CN")
        dlg.retranslate_ui()
        assert dlg.windowTitle() == "升级到 ATBCmder Pro"
        assert dlg.restore_button.text() == "恢复购买"
        assert dlg.purchase_button.text() == "购买终身授权"
        assert "支持 ATBCmder 开发" in dlg.title_label.text()
        assert "60" in dlg.info_label.text()

        i18n.change_language("zh_TW")
        dlg.retranslate_ui()
        assert dlg.windowTitle() == "升級到 ATBCmder Pro"
        assert dlg.restore_button.text() == "回復購買"
        assert dlg.purchase_button.text() == "購買終身授權"
        assert "支持 ATBCmder 開發" in dlg.title_label.text()
    finally:
        i18n.change_language(orig_lang)


def test_license_service_error_i18n(monkeypatch):
    from atbcmder.core import i18n
    from atbcmder.core.license_service import get_license_service

    svc = get_license_service()
    orig_lang = i18n.detect_system_language()
    try:
        i18n.change_language("zh_CN")
        assert svc._translate_error_code(1) == "用户取消了购买"
        assert svc._translate_error_code(2) == "未找到该商品"
        assert svc._translate_error_code(3) == "购买失败，请检查您的网络连接。"
        assert svc._translate_error_code(4) == "发生未知错误"

        i18n.change_language("zh_TW")
        assert svc._translate_error_code(1) == "使用者取消了購買"
        assert svc._translate_error_code(2) == "找不到該商品"
        assert svc._translate_error_code(3) == "購買失敗，請檢查您的網路連線。"
        assert svc._translate_error_code(4) == "發生未知錯誤"
    finally:
        i18n.change_language(orig_lang)


def test_linux_hides_license_badge_and_shows_macos_entry(qapp, qtbot, monkeypatch, tmp_path):
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.ui.main_window import MainWindow

    _pretend_platform(monkeypatch, "linux")
    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "session.xml")
    win = MainWindow()
    qtbot.addWidget(win)
    win.resize(1440, 800)
    win.show()
    qtbot.waitUntil(win.isVisible)
    win._update_license_badge(LicenseState.LICENSED)
    assert win._license_badge.property("license_available") is False
    assert win._license_badge.isHidden()

    texts = [a.text() for menu in win.menuBar().findChildren(type(win.menuBar().addMenu("x")))
             for a in menu.actions()]
    assert "Get ATBCmder for &macOS..." in texts
    assert "&License & Registration..." not in texts

    opened = []
    win.cmd_GetMacOSVersion = lambda: opened.append(True)
    win._open_paywall_dialog = lambda: opened.append("paywall")
    win.cmd_License()
    assert opened == [True]
    win.close()


def test_linux_about_dialog_free_edition(qapp, monkeypatch):
    from PySide6.QtGui import QDesktopServices

    from atbcmder.ui.dialogs import AboutDialog

    _pretend_platform(monkeypatch, "linux")
    urls: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: urls.append(url.toString())))
    dlg = AboutDialog()
    assert "License: Free Edition for Linux" in dlg.license_label.text()
    assert dlg.buy_btn.isHidden()
    assert not dlg.macos_promo_btn.isHidden()
    assert dlg.macos_promo_btn.text() == "Get ATBCmder for macOS..."
    assert dlg.desc_label.text() == "A modern, keyboard-native dual-pane file manager."
    dlg.macos_promo_btn.click()
    assert urls == ["https://cmder.aitobox.com"]
    dlg.retranslate_ui()
    assert not dlg.macos_promo_btn.isHidden()


def test_macos_about_dialog_keeps_buy_flow(qapp, monkeypatch):
    from atbcmder.ui.dialogs import AboutDialog

    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    dlg = AboutDialog()
    assert dlg.macos_promo_btn.isHidden()
    assert not dlg.buy_btn.isHidden()
    assert dlg.desc_label.text() == "A dual-pane file manager for macOS."
