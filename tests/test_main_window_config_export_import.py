"""
Unit tests for MainWindow cmd_ExportConfiguration and cmd_ImportConfiguration.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from atbcmder.core.config import Config
from atbcmder.ui.main_window import MainWindow


def test_main_window_cmd_export_configuration(qtbot, tmp_path, monkeypatch):
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")

    zip_target = tmp_path / "out_backup.zip"

    # Mock ExportConfigDialog to return accepted with credentials enabled
    class FakeExportDialog:
        deleted = False

        def __init__(self, parent=None):
            pass
        def exec(self):
            return QDialog.DialogCode.Accepted
        def deleteLater(self):
            FakeExportDialog.deleted = True
        @property
        def target_path(self):
            return str(zip_target)
        @property
        def include_credentials(self):
            return True
        @property
        def credential_password(self):
            return "TestPass123"

    monkeypatch.setattr("atbcmder.ui.main_window.ExportConfigDialog", FakeExportDialog)

    # Mock Keyring
    fake_keyring = {"ATBCmder_VFS:VFS_Passwords_JSON": json.dumps({"FTP1": "Pass1"})}
    monkeypatch.setattr("keyring.get_password", lambda s, u: fake_keyring.get(f"{s}:{u}"))
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: fake_keyring.update({f"{s}:{u}": p}))
    monkeypatch.setattr("keyring.delete_password", lambda s, u: fake_keyring.pop(f"{s}:{u}", None))

    win = MainWindow()
    qtbot.addWidget(win)

    messages = []
    monkeypatch.setattr(win, "_show_panel_message", lambda msg, timeout: messages.append(msg))

    win.cmd_ExportConfiguration()

    assert zip_target.exists()
    assert FakeExportDialog.deleted is True
    assert len(messages) == 1
    assert "successfully exported" in messages[0]


def test_main_window_cmd_export_configuration_without_deletelater(qtbot, tmp_path, monkeypatch):
    """Test that cmd_ExportConfiguration safely tolerates duck-typed mock dialogs lacking deleteLater()."""
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")

    zip_target = tmp_path / "out_backup_no_del.zip"

    class PlainMockDialog:
        def __init__(self, parent=None):
            pass
        def exec(self):
            return QDialog.DialogCode.Accepted
        @property
        def target_path(self):
            return str(zip_target)
        @property
        def include_credentials(self):
            return False
        @property
        def credential_password(self):
            return None

    monkeypatch.setattr("atbcmder.ui.main_window.ExportConfigDialog", PlainMockDialog)

    win = MainWindow()
    qtbot.addWidget(win)

    messages = []
    monkeypatch.setattr(win, "_show_panel_message", lambda msg, timeout: messages.append(msg))

    win.cmd_ExportConfiguration()

    assert zip_target.exists()
    assert len(messages) == 1
    assert "Configuration exported to" in messages[0]


def test_main_window_cmd_import_configuration(qtbot, tmp_path, monkeypatch):
    test_config_dir = tmp_path / "config"
    test_config_dir.mkdir()
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", test_config_dir / "atbcmder.xml")
    (test_config_dir / "atbcmder.xml").write_text("<CONFIG></CONFIG>", encoding="utf-8")

    # Create an encrypted backup
    fake_keyring = {"ATBCmder_VFS:VFS_Passwords_JSON": json.dumps({"ImportedServer": "RestoredPass"})}
    monkeypatch.setattr("keyring.get_password", lambda s, u: fake_keyring.get(f"{s}:{u}"))
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: fake_keyring.update({f"{s}:{u}": p}))
    monkeypatch.setattr("keyring.delete_password", lambda s, u: fake_keyring.pop(f"{s}:{u}", None))

    cfg = Config()
    backup_file = tmp_path / "test_import.zip"
    password = "CorrectPassword123"
    cfg.export_all_to_zip(backup_file, include_credentials=True, credential_password=password)

    # Clear fake keyring
    fake_keyring.clear()

    win = MainWindow()
    qtbot.addWidget(win)

    # Mock QFileDialog to select backup_file
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getOpenFileName", lambda *args, **kwargs: (str(backup_file), "zip"))
    # Mock QInputDialog to return the correct password
    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *args, **kwargs: (password, True))
    # Mock QMessageBox to accept confirmation
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)

    messages = []
    monkeypatch.setattr(win, "_show_panel_message", lambda msg, timeout: messages.append(msg))

    win.cmd_ImportConfiguration()

    assert len(messages) == 1
    assert "1 passwords" in messages[0]
    assert "ATBCmder_VFS:VFS_Passwords_JSON" in fake_keyring
    pwds = json.loads(fake_keyring["ATBCmder_VFS:VFS_Passwords_JSON"])
    assert pwds["ImportedServer"] == "RestoredPass"
