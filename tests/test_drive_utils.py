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
