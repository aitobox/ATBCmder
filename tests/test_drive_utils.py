"""
Unit tests for drive_utils and FilePanel drive combo two-state display.
"""

import os
import sys
import pytest
from PySide6.QtCore import Qt, QModelIndex
from PySide6.QtWidgets import QComboBox, QStyleOptionViewItem, QApplication
from PySide6.QtGui import QIcon

from atbcmder.utils.drive_utils import (
    format_fs_type,
    get_native_volume_name,
    get_volume_info,
    get_drive_icon,
    VolumeInfo,
)
from atbcmder.ui.delegates import MacComboBoxDelegate
from atbcmder.ui.file_panel import FilePanel, DriveComboBox


def test_format_fs_type():
    assert format_fs_type("apfs") == "APFS"
    assert format_fs_type("smbfs") == "SMB"
    assert format_fs_type("cifs") == "SMB"
    assert format_fs_type("exfat") == "ExFAT"
    assert format_fs_type("msdos") == "FAT32"
    assert format_fs_type("fat32") == "FAT32"
    assert format_fs_type("vfat") == "FAT32"
    assert format_fs_type("ext4") == "EXT4"
    assert format_fs_type("btrfs") == "Btrfs"
    assert format_fs_type("zfs") == "ZFS"
    assert format_fs_type("customfs") == "CUSTOMFS"
    assert format_fs_type("") == ""


def test_get_native_volume_name():
    # Root path
    root_name = get_native_volume_name("/")
    assert isinstance(root_name, str)
    assert len(root_name) > 0
    assert root_name != "/"
    if sys.platform == "darwin":
        try:
            from Foundation import NSFileManager
            expected = str(NSFileManager.defaultManager().displayNameAtPath_("/"))
            assert root_name == expected
        except Exception:
            assert len(root_name) > 0

    # Simulated volume path
    vol_name = get_native_volume_name("/Volumes/PortableSSD")
    if sys.platform == "darwin":
        assert vol_name == "PortableSSD"


def test_get_volume_info():
    info = get_volume_info("/", device="/dev/disk3s3s1", fstype="apfs")
    assert isinstance(info, VolumeInfo)
    assert info.mountpoint == "/"
    assert info.fstype == "APFS"
    assert info.device == "/dev/disk3s3s1"
    assert info.short_name != "/dev/disk3s3s1"
    assert "(" in info.detail_name and "APFS" in info.detail_name

    # External volume
    ext_info = get_volume_info("/Volumes/MyDisk", device="/dev/disk4s1", fstype="exfat")
    assert ext_info.short_name == "MyDisk"
    assert "MyDisk (/Volumes/MyDisk) · ExFAT" == ext_info.detail_name


def test_get_drive_icon(qtbot):
    icon_root = get_drive_icon("/")
    assert isinstance(icon_root, QIcon)
    assert not icon_root.isNull()

    icon_net = get_drive_icon(is_network=True)
    assert isinstance(icon_net, QIcon)
    assert not icon_net.isNull()


def test_mac_combobox_delegate_detail_role(qtbot):
    cb = QComboBox()
    qtbot.addWidget(cb)
    delegate = MacComboBoxDelegate(cb)
    cb.setItemDelegate(delegate)

    cb.addItem("Macintosh HD", "/")
    cb.setItemData(0, "Macintosh HD (/) · APFS", MacComboBoxDelegate.DETAIL_ROLE)

    # Collapsed button displays short name
    assert cb.currentText() == "Macintosh HD"

    # Delegate initStyleOption replaces text with detail name
    opt = QStyleOptionViewItem()
    idx = cb.model().index(0, 0)
    delegate.initStyleOption(opt, idx)
    assert opt.text == "Macintosh HD (/) · APFS"


def test_drive_combo_auto_expands_with_detail_text(qtbot):
    combo = DriveComboBox()
    combo.setFixedWidth(160)
    combo.resize(160, 26)
    qtbot.addWidget(combo)

    combo.addItem("Macintosh HD", "/")
    combo.setItemData(0, "Macintosh HD (/) · APFS [Very Long Volume Description for Measurement]", Qt.ItemDataRole.UserRole + 2)
    combo.showPopup()

    view_min_w = combo.view().minimumWidth()
    # Ensure popup width expanded beyond the combo width to fit detailed text
    assert view_min_w > combo.width()
    combo.hidePopup()


def test_file_panel_drive_refresh_two_state(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    combo = panel.drive_combo
    assert combo.count() > 0

    # Ensure no raw /dev/disk strings in currentText
    for i in range(combo.count()):
        text = combo.itemText(i)
        assert not text.startswith("[/dev/disk"), f"Raw device string found: {text}"
        
        detail = combo.itemData(i, Qt.ItemDataRole.UserRole + 2)
        if detail:
            assert isinstance(detail, str)
            # Detail should contain mount path or URI
            assert "(" in detail or "[" in detail

    # Test sync to root
    panel._sync_drive_combo_to_path("/")
    assert combo.currentData() == "/"


def test_get_cloud_drives_real_environment():
    from atbcmder.utils.drive_utils import get_cloud_drives
    drives = get_cloud_drives()
    assert isinstance(drives, list)
    seen_paths = set()
    for d in drives:
        assert isinstance(d, VolumeInfo)
        assert d.fstype == "Cloud"
        assert os.path.exists(d.mountpoint)
        real_p = os.path.realpath(d.mountpoint)
        assert real_p not in seen_paths, f"Duplicate cloud drive found: {d.mountpoint}"
        seen_paths.add(real_p)
        assert "(" not in d.short_name or not d.short_name.endswith(")") or "20" not in d.short_name


def test_get_cloud_drives_mocked(tmp_path, monkeypatch):
    import re
    from atbcmder.utils.drive_utils import get_cloud_drives

    fake_home = tmp_path / "user"
    fake_home.mkdir()

    # Setup mock CloudStorage
    fake_cs = fake_home / "Library" / "CloudStorage"
    fake_cs.mkdir(parents=True)
    (fake_cs / "OneDrive-Work").mkdir()
    (fake_cs / "Dropbox").mkdir()
    (fake_cs / "iCloud云盘-iCloudDrive (2025-01-01 12:00)").mkdir()  # Archived snapshot
    (fake_cs / ".DS_Store").write_text("mock")

    # Setup mock iCloud Drive
    fake_icloud = fake_home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    fake_icloud.mkdir(parents=True)

    # Setup symlink in user home
    symlink_onedrive = fake_home / "OneDrive"
    try:
        symlink_onedrive.symlink_to(fake_cs / "OneDrive-Work")
    except OSError:
        pass

    monkeypatch.setattr(os.path, "expanduser", lambda p: (str(fake_home) + p[1:]) if p.startswith("~") else p)

    # Force darwin platform behavior for this test
    monkeypatch.setattr(sys, "platform", "darwin")

    drives = get_cloud_drives()
    names = [d.short_name for d in drives]
    mounts = [d.mountpoint for d in drives]

    # Should include iCloud Drive, OneDrive-Work, Dropbox
    assert any("iCloud" in n for n in names)
    assert any("OneDrive-Work" in n for n in names)
    assert any("Dropbox" in n for n in names)

    # Archived snapshot should be excluded
    assert not any("2025-01-01" in m for m in mounts)
    assert not any(".DS_Store" in m for m in mounts)

    # Should deduplicate symlink
    assert len(drives) == 3


def test_file_panel_refresh_includes_cloud_drives(qtbot, tmp_path):
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)

    combo = panel.drive_combo
    cloud_items = []
    for i in range(combo.count()):
        text = combo.itemText(i)
        if text.startswith("☁️"):
            cloud_items.append((text, combo.itemData(i)))

    from atbcmder.utils.drive_utils import get_cloud_drives
    expected_clouds = get_cloud_drives()
    if expected_clouds:
        assert len(cloud_items) == len(expected_clouds)
        first_cloud_path = expected_clouds[0].mountpoint
        panel._sync_drive_combo_to_path(first_cloud_path)
        assert combo.currentData() == first_cloud_path
        assert combo.currentText().startswith("☁️")

        # Test symlink sync if ~/OneDrive exists on user's machine
        symlink_od = os.path.expanduser("~/OneDrive")
        if os.path.islink(symlink_od):
            panel._sync_drive_combo_to_path(symlink_od)
            assert combo.currentText().startswith("☁️")



