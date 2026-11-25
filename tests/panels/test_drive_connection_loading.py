"""Drive-list refresh reads saved connection metadata once, without caching it."""

from dataclasses import asdict

import psutil
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QWidget
from pytestqt.qtbot import QtBot

from atbcmder.ui import file_panel
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.vfs_config import VFSConfig


class DriveListHarness(QWidget):
    """Exercise the real population method without creating directory workers."""

    _refresh_drive_list = file_panel.FilePanel._refresh_drive_list

    def __init__(self) -> None:
        super().__init__()
        self.drive_combo = QComboBox(self)


def test_drive_refresh_loads_connections_once_and_sees_changes(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(psutil, "disk_partitions", lambda **kwargs: [])
    monkeypatch.setattr(file_panel, "get_cloud_drives", lambda: [])
    monkeypatch.setattr(file_panel, "get_drive_icon", lambda *args, **kwargs: QIcon())
    load_calls: list[ConnectionManager] = []
    original_load = ConnectionManager.load

    def counted_load(manager: ConnectionManager) -> None:
        load_calls.append(manager)
        original_load(manager)

    def unexpected_keyring(manager: ConnectionManager) -> dict:
        pytest.fail("Metadata-only refresh must not read the keychain")

    monkeypatch.setattr(ConnectionManager, "load", counted_load)
    monkeypatch.setattr(ConnectionManager, "_load_all_passwords", unexpected_keyring)
    cfg = VFSConfig()
    panel = DriveListHarness()
    qtbot.addWidget(panel)
    for label, host in [("First", "one.invalid"), ("Changed", "two.invalid")]:
        conn = ConnectionConfig(label=label, scheme="sftp", host=host, user="test", remote_path="/files")
        cfg.set_connections([asdict(conn)])
        cfg.save()
        load_calls.clear()
        panel._refresh_drive_list()
        assert len(load_calls) == 1
        assert panel.drive_combo.count() == 1
        assert panel.drive_combo.itemText(0) == f"[SFTP] {label}"
        assert panel.drive_combo.itemData(0) == conn.uri
        assert conn.uri in panel.drive_combo.itemData(0, Qt.ItemDataRole.UserRole + 2)
        assert not panel.drive_combo.signalsBlocked()
