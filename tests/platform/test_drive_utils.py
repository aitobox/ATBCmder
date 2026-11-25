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





# ---------------------------------------------------------------------------
# Issue #187: cloud drive detection inside the macOS App Sandbox
# ---------------------------------------------------------------------------

def _sandbox_env(monkeypatch, tmp_path):
    """Simulate a sandbox: $HOME is the container, real home is elsewhere."""
    import atbcmder.utils.drive_utils as du

    real = tmp_path / "real_home"
    container = tmp_path / "container" / "Library" / "Containers" / "app" / "Data"
    real.mkdir()
    container.mkdir(parents=True)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("APP_SANDBOX_CONTAINER_ID", "com.example.app")
    monkeypatch.setenv("HOME", str(container))

    def _fake_expand_user(p: str) -> str:
        if p == "~":
            return str(real)
        if p.startswith("~/"):
            return os.path.join(str(real), p[2:])
        return p

    monkeypatch.setattr(du, "expand_user", _fake_expand_user)
    monkeypatch.setattr(du, "get_native_volume_name", lambda p: os.path.basename(p))
    return du, real, container


def test_get_cloud_drives_sandbox_resolves_real_home(tmp_path, monkeypatch):
    du, real, container = _sandbox_env(monkeypatch, tmp_path)
    cs = real / "Library" / "CloudStorage"
    (cs / "OneDrive-Personal").mkdir(parents=True)
    # A decoy in the container must be ignored
    (container / "Library" / "CloudStorage" / "Decoy").mkdir(parents=True)
    monkeypatch.setattr(du, "_installed_cloud_apps", lambda: [])

    drives = du.get_cloud_drives()
    mounts = [d.mountpoint for d in drives]
    assert str(cs / "OneDrive-Personal") in mounts
    assert not any("Decoy" in m for m in mounts)
    od = next(d for d in drives if d.mountpoint.endswith("OneDrive-Personal"))
    assert od.accessible is True
    assert od.device == "onedrive"


def test_get_cloud_drives_unreadable_cloudstorage_adds_placeholders(tmp_path, monkeypatch):
    du, real, _ = _sandbox_env(monkeypatch, tmp_path)
    cs = real / "Library" / "CloudStorage"
    cs.mkdir(parents=True)
    monkeypatch.setattr(du, "is_dir_readable", lambda p: os.path.abspath(p) != str(cs))
    monkeypatch.setattr(
        du, "_installed_cloud_apps", lambda: [("onedrive", "OneDrive"), ("dropbox", "Dropbox")]
    )

    drives = du.get_cloud_drives()
    placeholders = [d for d in drives if not d.accessible]
    assert {d.device for d in placeholders} == {"onedrive", "dropbox"}
    assert all(d.mountpoint == str(cs) for d in placeholders)
    assert all(d.fstype == "Cloud" for d in placeholders)


def test_get_cloud_drives_readable_cloudstorage_no_placeholders(tmp_path, monkeypatch):
    du, real, _ = _sandbox_env(monkeypatch, tmp_path)
    (real / "Library" / "CloudStorage" / "Dropbox").mkdir(parents=True)
    monkeypatch.setattr(du, "_installed_cloud_apps", lambda: [("onedrive", "OneDrive")])

    drives = du.get_cloud_drives()
    assert all(d.accessible for d in drives)
    assert [d.device for d in drives] == ["dropbox"]


def test_get_cloud_drives_placeholder_skipped_when_provider_found(tmp_path, monkeypatch):
    du, real, _ = _sandbox_env(monkeypatch, tmp_path)
    cs = real / "Library" / "CloudStorage"
    cs.mkdir(parents=True)
    (real / "Dropbox").mkdir()  # readable legacy home sync folder
    monkeypatch.setattr(du, "is_dir_readable", lambda p: os.path.abspath(p) != str(cs))
    monkeypatch.setattr(
        du, "_installed_cloud_apps", lambda: [("onedrive", "OneDrive"), ("dropbox", "Dropbox")]
    )

    drives = du.get_cloud_drives()
    assert sorted(d.device for d in drives) == ["dropbox", "onedrive"]
    assert next(d for d in drives if d.device == "dropbox").accessible is True


def test_installed_cloud_apps_probe(tmp_path, monkeypatch):
    import atbcmder.utils.drive_utils as du

    apps = tmp_path / "Applications"
    (apps / "OneDrive.app").mkdir(parents=True)
    (apps / "Google Drive.app").mkdir()
    monkeypatch.setattr(du, "_APPLICATION_DIRS", (str(apps),))
    found = du._installed_cloud_apps()
    assert ("onedrive", "OneDrive") in found
    assert ("gdrive", "Google Drive") in found
    assert all(p != "dropbox" for p, _ in found)


class _FakeDialog:
    """Stand-in for PermissionOnboardingDialog that records its target."""

    instances: list["_FakeDialog"] = []
    on_exec = None

    def __init__(self, parent=None, target_path=None):
        self.target_path = target_path
        _FakeDialog.instances.append(self)

    def exec(self) -> int:
        if _FakeDialog.on_exec:
            _FakeDialog.on_exec()
        return 0


def _panel_with_locked_cloud(qtbot, tmp_path, monkeypatch, grant: bool):
    import atbcmder.platform.macos_sandbox as ms
    import atbcmder.ui.permission_onboarding as po

    start = tmp_path / "start"
    start.mkdir()
    cloud = tmp_path / "CloudStorage"
    cloud.mkdir()
    state = {"granted": False}

    panel = FilePanel(str(start))
    qtbot.addWidget(panel)

    monkeypatch.setattr(ms, "is_sandboxed", lambda: True)
    monkeypatch.setattr(ms, "has_full_disk_access", lambda: False)
    monkeypatch.setattr(
        ms, "is_dir_readable",
        lambda p: state["granted"] or os.path.abspath(p) != str(cloud),
    )
    _FakeDialog.instances = []
    _FakeDialog.on_exec = (lambda: state.update(granted=True)) if grant else None
    monkeypatch.setattr(po, "PermissionOnboardingDialog", _FakeDialog)

    refreshed = []
    orig_refresh = panel._refresh_drive_list

    def _refresh() -> None:
        refreshed.append(True)
        orig_refresh()
        _add_cloud_item(panel, cloud)

    monkeypatch.setattr(panel, "_refresh_drive_list", _refresh)
    panel.drive_combo.blockSignals(True)
    _add_cloud_item(panel, cloud)
    panel.drive_combo.blockSignals(False)
    return panel, cloud, start, refreshed


def _add_cloud_item(panel, cloud) -> None:
    from atbcmder.ui.file_panel import _CLOUD_ITEM_ROLE

    panel.drive_combo.addItem("☁️ OneDrive", str(cloud))
    panel.drive_combo.setItemData(panel.drive_combo.count() - 1, True, _CLOUD_ITEM_ROLE)


def test_drive_select_unreadable_cloud_grant_navigates(qtbot, tmp_path, monkeypatch):
    panel, cloud, _, refreshed = _panel_with_locked_cloud(qtbot, tmp_path, monkeypatch, grant=True)
    navigated = []
    monkeypatch.setattr(panel.current_model(), "navigate_to", lambda p: navigated.append(p))

    panel._on_drive_combo_changed(panel.drive_combo.count() - 1)

    assert [d.target_path for d in _FakeDialog.instances] == [str(cloud)]
    assert refreshed
    assert navigated == [str(cloud)]


def test_drive_select_unreadable_cloud_cancel_stays(qtbot, tmp_path, monkeypatch):
    panel, cloud, start, refreshed = _panel_with_locked_cloud(qtbot, tmp_path, monkeypatch, grant=False)
    navigated = []
    monkeypatch.setattr(panel.current_model(), "navigate_to", lambda p: navigated.append(p))

    panel._on_drive_combo_changed(panel.drive_combo.count() - 1)

    assert len(_FakeDialog.instances) == 1
    assert navigated == []
    assert not refreshed
    assert panel.drive_combo.currentData() != str(cloud)


def test_drive_select_readable_path_skips_dialog(qtbot, tmp_path, monkeypatch):
    panel, _, start, _ = _panel_with_locked_cloud(qtbot, tmp_path, monkeypatch, grant=False)
    navigated = []
    monkeypatch.setattr(panel.current_model(), "navigate_to", lambda p: navigated.append(p))
    panel.drive_combo.blockSignals(True)
    panel.drive_combo.addItem("Start", str(start))
    panel.drive_combo.blockSignals(False)

    panel._on_drive_combo_changed(panel.drive_combo.count() - 1)

    assert _FakeDialog.instances == []
    assert navigated == [str(start)]


def test_drive_select_unreadable_non_cloud_skips_dialog(qtbot, tmp_path, monkeypatch):
    panel, cloud, _, _ = _panel_with_locked_cloud(qtbot, tmp_path, monkeypatch, grant=False)
    navigated = []
    monkeypatch.setattr(panel.current_model(), "navigate_to", lambda p: navigated.append(p))
    panel.drive_combo.blockSignals(True)
    panel.drive_combo.addItem("Plain volume", str(cloud))  # unreadable, not a cloud item
    panel.drive_combo.blockSignals(False)

    panel._on_drive_combo_changed(panel.drive_combo.count() - 1)

    assert _FakeDialog.instances == []
    assert navigated == [str(cloud)]


def test_file_panel_marks_inaccessible_cloud_items(qtbot, tmp_path, monkeypatch):
    import atbcmder.ui.file_panel as fp
    from atbcmder.utils.drive_utils import VolumeInfo

    locked = VolumeInfo(str(tmp_path), "OneDrive", "OneDrive", "Cloud", "onedrive", accessible=False)
    monkeypatch.setattr(fp, "get_cloud_drives", lambda: [locked])
    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    combo = panel.drive_combo
    idx = next(i for i in range(combo.count()) if combo.itemText(i) == "☁️ OneDrive")
    assert combo.itemData(idx, fp._CLOUD_ITEM_ROLE) is True
    assert combo.itemData(idx, Qt.ItemDataRole.ToolTipRole)
    assert "Access required" in combo.itemData(idx, Qt.ItemDataRole.UserRole + 2)
