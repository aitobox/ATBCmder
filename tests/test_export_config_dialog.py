"""
Unit tests for ExportConfigDialog.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.ui.export_config_dialog import ExportConfigDialog


def test_export_config_dialog_initial_state(qtbot):
    dlg = ExportConfigDialog()
    qtbot.addWidget(dlg)

    assert "atbcmder-config.zip" in dlg.txt_path.text()
    assert dlg.chk_credentials.isChecked() is False
    assert dlg.grp_encryption.isEnabled() is False
    assert dlg.include_credentials is False
    assert dlg.credential_password is None


def test_export_config_dialog_toggle_credentials(qtbot):
    dlg = ExportConfigDialog()
    qtbot.addWidget(dlg)

    dlg.chk_credentials.setChecked(True)
    assert dlg.grp_encryption.isEnabled() is True
    assert dlg.include_credentials is True

    dlg.txt_password.setText("Secret123")
    dlg.txt_confirm.setText("Secret123")
    assert dlg.credential_password == "Secret123"

    # Unchecking clears password and disables group
    dlg.chk_credentials.setChecked(False)
    assert dlg.grp_encryption.isEnabled() is False
    assert dlg.txt_password.text() == ""
    assert dlg.txt_confirm.text() == ""
    assert dlg.credential_password is None


def test_export_config_dialog_password_mismatch(qtbot, monkeypatch):
    dlg = ExportConfigDialog()
    qtbot.addWidget(dlg)

    dlg.chk_credentials.setChecked(True)
    dlg.txt_password.setText("Password123")
    dlg.txt_confirm.setText("DifferentPassword456")

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *args, **kwargs: warnings.append(text))

    dlg._on_export()
    assert len(warnings) == 1
    assert "passwords you entered do not match" in warnings[0]
    assert dlg.result() == 0  # Not accepted


def test_export_config_dialog_password_too_short(qtbot, monkeypatch):
    dlg = ExportConfigDialog()
    qtbot.addWidget(dlg)

    dlg.chk_credentials.setChecked(True)
    dlg.txt_password.setText("12345")
    dlg.txt_confirm.setText("12345")

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *args, **kwargs: warnings.append(text))

    dlg._on_export()
    assert len(warnings) == 1
    assert "at least 6 characters" in warnings[0]


def test_export_config_dialog_unencrypted_warning_confirm(qtbot, monkeypatch):
    dlg = ExportConfigDialog()
    qtbot.addWidget(dlg)

    dlg.chk_credentials.setChecked(True)
    # Leave passwords empty

    warnings = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda parent, title, text, buttons, default: warnings.append(text) or QMessageBox.StandardButton.Yes,
    )

    dlg._on_export()
    assert len(warnings) == 1
    assert "UNENCRYPTED" in warnings[0]
    assert dlg.result() == 1  # Accepted
    assert dlg.include_credentials is True
    assert dlg.credential_password is None


def test_export_config_dialog_encrypted_accept(qtbot):
    dlg = ExportConfigDialog()
    qtbot.addWidget(dlg)

    dlg.txt_path.setText("/tmp/test_backup.zip")
    dlg.chk_credentials.setChecked(True)
    dlg.txt_password.setText("SuperSecret2026")
    dlg.txt_confirm.setText("SuperSecret2026")

    dlg._on_export()
    assert dlg.result() == 1
    assert dlg.target_path == "/tmp/test_backup.zip"
    assert dlg.include_credentials is True
    assert dlg.credential_password == "SuperSecret2026"


def test_export_config_dialog_i18n_zh_cn(qtbot):
    from atbcmder.core import i18n
    orig_lang = i18n.current_language()
    try:
        i18n.set_language("zh_CN")
        dlg = ExportConfigDialog()
        qtbot.addWidget(dlg)

        assert dlg.windowTitle() == "导出配置"
        assert dlg.grp_file.title() == "备份目标"
        assert dlg.btn_browse.text() == "浏览..."
        assert dlg.chk_credentials.text() == "包含网络连接密码和网盘凭据 (钥匙串)"
        assert dlg.grp_encryption.title() == "凭据加密 (可选)"
        assert dlg.lbl_password.text() == "密码："
        assert dlg.txt_password.placeholderText() == "可选加密密码"
        assert dlg.lbl_confirm.text() == "确认："
        assert dlg.txt_confirm.placeholderText() == "再次输入密码确认"
        assert dlg.lbl_hint.text() == "留空表示明文导出凭据（将显示安全警告）。"
        assert dlg.btn_cancel.text() == "取消"
        assert dlg.btn_export.text() == "导出"
    finally:
        i18n.set_language(orig_lang or "en")


def test_export_config_dialog_unencrypted_warning_i18n_zh_cn(qtbot, monkeypatch):
    from atbcmder.core import i18n
    orig_lang = i18n.current_language()
    try:
        i18n.set_language("zh_CN")
        dlg = ExportConfigDialog()
        qtbot.addWidget(dlg)

        dlg.chk_credentials.setChecked(True)

        captured_title = []
        captured_text = []

        def fake_warning(parent, title, text, buttons, default):
            captured_title.append(title)
            captured_text.append(text)
            return QMessageBox.StandardButton.No

        monkeypatch.setattr(QMessageBox, "warning", fake_warning)
        dlg._on_export()

        assert len(captured_title) == 1
        assert captured_title[0] == "明文凭据安全警告"
        assert "备份文件将包含未加密的网络连接密码和网盘访问凭据" in captured_text[0]
        assert "确定要在不设置密码保护的情况下继续导出吗" in captured_text[0]
    finally:
        i18n.set_language(orig_lang or "en")
