"""
Tests for native dialog button order.

Dialog buttons carry ``QDialogButtonBox`` roles and the platform decides their order,
so on macOS Cancel sits to the left of the default button (Apple HIG). The offscreen
test platform reports Windows layout, so the macOS order is checked by giving the
button box a style that reports ``MacLayout``.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QProxyStyle,
    QPushButton,
    QStyle,
)

from atbcmder.utils.qmessagebox_patch import NativeDialogStyle, apply_native_dialog_style

Role = QDialogButtonBox.ButtonRole


class _MacLayoutStyle(QProxyStyle):
    """Reports the macOS button layout, as the Cocoa platform theme does."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_DialogButtonLayout:
            return QDialogButtonBox.ButtonLayout.MacLayout.value
        return super().styleHint(hint, option, widget, returnData)


@pytest.fixture
def mac_style():
    style = NativeDialogStyle(_MacLayoutStyle("Fusion"))
    yield style


def _visual_order(bb: QDialogButtonBox) -> list[QPushButton]:
    lay = bb.layout()
    return [
        w for i in range(lay.count())
        if isinstance(w := lay.itemAt(i).widget(), QPushButton)
    ]


# ---------------------------------------------------------------------------
# Style: no forced layout
# ---------------------------------------------------------------------------

def test_native_style_does_not_override_button_layout():
    """NativeDialogStyle passes SH_DialogButtonLayout through to the platform style."""
    base = _MacLayoutStyle("Fusion")
    style = NativeDialogStyle(base)
    assert (
        style.styleHint(QStyle.StyleHint.SH_DialogButtonLayout)
        == QDialogButtonBox.ButtonLayout.MacLayout.value
    )


def test_native_style_hides_mnemonics_on_macos(monkeypatch: pytest.MonkeyPatch):
    style = NativeDialogStyle("Fusion")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert style.styleHint(QStyle.StyleHint.SH_UnderlineShortcut) == 0


def test_apply_native_dialog_style_is_idempotent(qapp):
    apply_native_dialog_style(qapp)
    first = qapp.style()
    assert isinstance(first, NativeDialogStyle)
    apply_native_dialog_style(qapp)
    assert qapp.style() is first


def test_theme_manager_keeps_native_style(qapp):
    """Applying a theme installs the native style once, even under a style sheet."""
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.utils import qmessagebox_patch

    manager = ThemeManager.instance()
    for theme_name in ("classic", "stylish"):
        manager.apply(theme_name)
        installed = qmessagebox_patch._installed_style
        assert isinstance(installed, NativeDialogStyle)
        assert qmessagebox_patch._native_style_installed(qapp)
        assert installed.styleHint(QStyle.StyleHint.SH_DialogButtonLayout) == (
            installed.baseStyle().styleHint(QStyle.StyleHint.SH_DialogButtonLayout)
        )
        # Showing dialogs re-runs apply_native_dialog_style(); it must not re-wrap the style.
        apply_native_dialog_style(qapp)
        assert qmessagebox_patch._installed_style is installed


# ---------------------------------------------------------------------------
# Message boxes follow the platform order
# ---------------------------------------------------------------------------

def test_message_box_uses_mac_order(qapp, mac_style):
    msg = QMessageBox()
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    bb = msg.findChild(QDialogButtonBox)
    bb.setStyle(mac_style)
    order = _visual_order(bb)
    assert order.index(msg.button(QMessageBox.StandardButton.No)) < order.index(
        msg.button(QMessageBox.StandardButton.Yes)
    )

    msg2 = QMessageBox()
    msg2.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
    bb2 = msg2.findChild(QDialogButtonBox)
    bb2.setStyle(mac_style)
    order2 = _visual_order(bb2)
    assert order2.index(msg2.button(QMessageBox.StandardButton.Cancel)) < order2.index(
        msg2.button(QMessageBox.StandardButton.Ok)
    )


@pytest.mark.parametrize("which", [QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No])
def test_message_box_click_returns_standard_button(qapp, which):
    msg = QMessageBox()
    msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    QTimer.singleShot(10, msg.button(which).click)
    assert msg.exec() == which


# ---------------------------------------------------------------------------
# Migrated dialogs carry the right roles
# ---------------------------------------------------------------------------

def _copy_dialog():
    from atbcmder.ui.copy_dialog import CopyDialog
    dlg = CopyDialog(sources=["/tmp/a.txt"], dest_dir="/tmp/dest")
    return dlg, dlg.button_box, dlg.start_btn, dlg.cancel_btn


def _password_dialog():
    from atbcmder.ui.network_password_dialog import NetworkPasswordDialog
    dlg = NetworkPasswordDialog(label="FTP Site", scheme="ftp", host="ftp.test.com", user="test")
    return dlg, dlg.button_box, dlg.btn_connect, dlg.btn_cancel


def _multi_rename_dialog(tmp_path):
    from atbcmder.ui.multi_rename import MultiRenameDialog
    f = tmp_path / "a.txt"
    f.write_text("x")
    dlg = MultiRenameDialog([str(f)])
    return dlg, dlg.button_box, dlg.start_btn, dlg.close_btn


def _network_connection_dialog():
    from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
    dlg = NetworkConnectionDialog()
    return dlg, dlg.button_box, dlg.connect_btn, dlg.cancel_btn


def _connection_manager_dialog():
    from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
    with patch("atbcmder.vfs.connection_manager.VFSConfig") as cfg_cls:
        cfg = MagicMock()
        cfg.get_connections.return_value = []
        cfg_cls.return_value = cfg
        dlg = ConnectionManagerDialog()
    return dlg, dlg._action_bar, dlg._btn_connect, dlg._btn_cancel


def _progress_dialog():
    from atbcmder.ui.dialogs import FileOpProgressDialog
    dlg = FileOpProgressDialog("Copy")
    return dlg, dlg.button_box, None, dlg.cancel_btn


def _dir_conflict_dialog(tmp_path):
    from atbcmder.ui.dialogs import DirConflictDialog
    (tmp_path / "src").mkdir()
    (tmp_path / "dst").mkdir()
    dlg = DirConflictDialog(str(tmp_path / "src"), str(tmp_path / "dst"))
    return dlg, dlg.button_box, dlg.btn_merge, dlg.btn_cancel


def _overwrite_dialog(tmp_path):
    from atbcmder.ui.dialogs import OverwriteDialog
    s, d = tmp_path / "s.txt", tmp_path / "d.txt"
    s.write_text("a")
    d.write_text("b")
    dlg = OverwriteDialog(str(s), str(d))
    return dlg, dlg.button_box, dlg.btn_overwrite, dlg.btn_cancel


def _release_notes_dialog():
    from atbcmder.ui.dialogs import ReleaseNotesDialog
    dlg = ReleaseNotesDialog(from_version=None, target_version="1.5.0")
    return dlg, dlg.button_box, dlg.ok_btn, None


_BUILDERS: dict[str, Callable] = {
    "copy": lambda tmp: _copy_dialog(),
    "password": lambda tmp: _password_dialog(),
    "multi_rename": _multi_rename_dialog,
    "network_connection": lambda tmp: _network_connection_dialog(),
    "connection_manager": lambda tmp: _connection_manager_dialog(),
    "progress": lambda tmp: _progress_dialog(),
    "dir_conflict": _dir_conflict_dialog,
    "overwrite": _overwrite_dialog,
    "release_notes": lambda tmp: _release_notes_dialog(),
}


@pytest.mark.parametrize("name", sorted(_BUILDERS))
def test_dialog_buttons_carry_roles(qapp, tmp_path, mac_style, name):
    dlg, bb, accept_btn, reject_btn = _BUILDERS[name](tmp_path)
    try:
        assert isinstance(dlg, QDialog)
        if accept_btn is not None:
            assert bb.buttonRole(accept_btn) == Role.AcceptRole
            assert accept_btn.isDefault(), "the accept button must be the explicit default"
        if reject_btn is not None:
            assert bb.buttonRole(reject_btn) == Role.RejectRole
            assert not reject_btn.isDefault()

        # macOS order: Cancel to the left of the default button, both at the right edge.
        bb.setStyle(mac_style)
        order = _visual_order(bb)
        if accept_btn is not None and reject_btn is not None:
            assert order.index(reject_btn) < order.index(accept_btn)
            assert order[-1] is accept_btn
        elif accept_btn is not None:
            assert order[-1] is accept_btn
        else:
            assert order[-1] is reject_btn
    finally:
        dlg.deleteLater()
