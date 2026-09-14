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
    assert dialog.minimumWidth() == 460
    assert dialog.maximumWidth() == 460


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


def test_main_window_toolbar_badge_visibility(qapp, monkeypatch):
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setenv("ATB_LICENSE_MOCK", "UNKNOWN")
    win = MainWindow()
    assert win.statusBar().isHidden()
    assert win._license_badge.isHidden()

    win._update_license_badge(LicenseState.TRIAL_ACTIVE)
    assert not win._license_badge.isHidden()
    assert "Trial:" in win._license_badge.text()

    win._update_license_badge(LicenseState.TRIAL_EXPIRED)
    assert not win._license_badge.isHidden()
    assert "Trial Expired" in win._license_badge.text()

    win._update_license_badge(LicenseState.LICENSED)
    assert not win._license_badge.isHidden()
    assert "Pro" in win._license_badge.text()

    win._update_license_badge(LicenseState.UNKNOWN)
    assert win._license_badge.isHidden()


def test_main_window_toolbar_badge_position_and_click(qapp, monkeypatch):
    from atbcmder.ui.main_window import MainWindow

    monkeypatch.setenv("ATB_LICENSE_MOCK", "TRIAL_ACTIVE")
    monkeypatch.setenv("ATB_TRIAL_DAYS_MOCK", "30")
    win = MainWindow()
    win.show()
    win.resize(1000, 600)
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



