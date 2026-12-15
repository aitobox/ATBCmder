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


# ---------------------------------------------------------------------------
# Linux Drive List filtering (must not affect macOS)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mountpoint", "fstype", "device", "opts"),
    [
        ("/", "ext4", "/dev/sda2", "rw,relatime"),
        ("/", "overlay", "overlay", "rw"),  # container / live-boot root
        ("/home", "btrfs", "/dev/nvme0n1p3", "rw,relatime,subvol=/home"),
        ("/opt", "btrfs", "/dev/sdb1", "rw,relatime"),
        ("/media/alice/USB_DRIVE", "vfat", "/dev/sdc1", "rw,nosuid,nodev"),
        ("/run/media/alice/Backup", "exfat", "/dev/sdd1", "rw,nosuid,nodev"),
        ("/mnt/naspool", "cifs", "//192.168.100.112/NASPool", "rw,relatime"),
        ("/mnt/nfs_share", "nfs4", "192.168.1.10:/export", "rw,relatime"),
        ("/home/alice/remote", "fuse.sshfs", "alice@server:/data", "rw,nosuid,nodev"),
        ("/tank/media", "zfs", "tank/media", "rw,xattr"),
        ("/mnt/iso", "iso9660", "/dev/loop5", "ro,relatime"),
        ("/media/alice/DataNTFS", "fuseblk", "/dev/sde1", "rw,allow_other"),
    ],
)
def test_should_include_linux_mount_keeps_valuable_mounts(mountpoint, fstype, device, opts):
    from atbcmder.utils.drive_utils import should_include_linux_mount

    assert should_include_linux_mount(mountpoint, fstype, device, opts) is True


@pytest.mark.parametrize(
    ("mountpoint", "fstype", "device", "opts"),
    [
        ("", "ext4", "/dev/sda2", "rw"),
        ("/sys", "sysfs", "sysfs", "rw,nosuid,nodev,noexec"),
        ("/sys/fs/cgroup", "cgroup2", "cgroup2", "rw,nosuid,nodev,noexec"),
        ("/proc", "proc", "proc", "rw,nosuid,nodev,noexec"),
        ("/dev", "devtmpfs", "udev", "rw,nosuid"),
        ("/dev/pts", "devpts", "devpts", "rw,nosuid,noexec"),
        ("/dev/shm", "tmpfs", "tmpfs", "rw,nosuid,nodev"),
        ("/run", "tmpfs", "tmpfs", "rw,nosuid,nodev,noexec"),
        ("/run/user/1000", "tmpfs", "tmpfs", "rw,nosuid,nodev"),
        ("/run/user/1000/doc", "fuse.portal", "portal", "rw,nosuid,nodev"),
        ("/run/user/1000/gvfs", "fuse.gvfsd-fuse", "gvfsd-fuse", "rw,nosuid,nodev"),
        ("/run/user/1000/gnome-remote-desktop/cliprdr-IX6THt", "fuse", "/dev/fuse", "rw"),
        ("/run/snapd/ns/firefox.mnt", "nsfs", "nsfs", "rw"),
        ("/run/docker/netns/190a98181a70", "nsfs", "nsfs", "rw"),
        ("/snap/firefox/9057", "squashfs", "/dev/loop10", "ro,nodev"),
        ("/opt/docker/overlay2/5153e2ed/merged", "overlay", "overlay", "rw"),
        ("/var/lib/docker/btrfs", "btrfs", "/dev/sdb1", "rw"),
        ("/var/lib/containers/storage", "ext4", "/dev/sda3", "rw"),
        ("/var/log", "btrfs", "/dev/sda2", "rw,subvol=/var/log"),
        ("/.snapshots", "btrfs", "/dev/sda2", "rw,subvol=/.snapshots"),
        ("/boot", "ext4", "/dev/sda1", "rw,relatime"),
        ("/boot/efi", "vfat", "/dev/sda1", "rw,relatime"),
        ("/efi", "vfat", "/dev/sda1", "rw,relatime"),
        ("/tmp", "tmpfs", "tmpfs", "rw,nosuid,nodev"),
        ("/tmp/.mount_App123", "fuse.appimage", "App.AppImage", "ro"),
        ("/data/hidden", "ext4", "/dev/sdf1", "rw,relatime,x-gvfs-hide"),
        ("/weird/kernel", "some_new_kernelfs", "none", "rw"),
    ],
)
def test_should_include_linux_mount_excludes_noise(mountpoint, fstype, device, opts):
    from atbcmder.utils.drive_utils import should_include_linux_mount

    assert should_include_linux_mount(mountpoint, fstype, device, opts) is False


def test_is_network_fstype():
    from atbcmder.utils.drive_utils import is_network_fstype

    for fs in ("smbfs", "cifs", "smb3", "nfs", "nfs4", "afp", "davfs", "sshfs", "fuse.sshfs", "9p"):
        assert is_network_fstype(fs) is True
    for fs in ("ext4", "apfs", "btrfs", "exfat", "tmpfs", ""):
        assert is_network_fstype(fs) is False


def test_collect_drive_snapshot_linux_filters_noise(monkeypatch):
    from types import SimpleNamespace
    import psutil
    import atbcmder.ui.file_panel as fp
    from atbcmder.vfs.connection_manager import ConnectionManager

    monkeypatch.setattr(sys, "platform", "linux")
    fake_parts = [
        SimpleNamespace(device="sysfs", mountpoint="/sys", fstype="sysfs", opts="rw"),
        SimpleNamespace(device="proc", mountpoint="/proc", fstype="proc", opts="rw"),
        SimpleNamespace(device="/dev/sda2", mountpoint="/", fstype="ext4", opts="rw"),
        SimpleNamespace(device="/dev/sda1", mountpoint="/boot/efi", fstype="vfat", opts="rw"),
        SimpleNamespace(device="/dev/loop10", mountpoint="/snap/firefox/9057", fstype="squashfs", opts="ro"),
        SimpleNamespace(device="/dev/sdb1", mountpoint="/opt", fstype="btrfs", opts="rw"),
        SimpleNamespace(device="overlay", mountpoint="/opt/docker/overlay2/abc/merged", fstype="overlay", opts="rw"),
        SimpleNamespace(device="gvfsd-fuse", mountpoint="/run/user/1000/gvfs", fstype="fuse.gvfsd-fuse", opts="rw"),
        SimpleNamespace(device="/dev/sdc1", mountpoint="/run/media/alice/USB", fstype="exfat", opts="rw"),
        SimpleNamespace(device="//192.168.100.112/NASPool", mountpoint="/mnt/naspool", fstype="cifs", opts="rw"),
        SimpleNamespace(device="192.168.100.10:/share", mountpoint="/mnt/nfs", fstype="nfs4", opts="rw"),
    ]
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: fake_parts)
    monkeypatch.setattr(fp, "get_cloud_drives", lambda: [])
    monkeypatch.setattr(ConnectionManager, "list_connections", lambda self: [])

    icon_calls: list[tuple[str, bool]] = []

    def _fake_icon(path: str = "", is_network: bool = False) -> QIcon:
        icon_calls.append((path, is_network))
        return QIcon()

    monkeypatch.setattr(fp, "get_drive_icon", _fake_icon)

    snapshot = fp.collect_drive_snapshot()
    mounts = [item.data for item in snapshot]
    assert mounts == ["/", "/opt", "/run/media/alice/USB", "/mnt/naspool", "/mnt/nfs"]
    assert dict(icon_calls) == {
        "/": False,
        "/opt": False,
        "/run/media/alice/USB": False,
        "/mnt/naspool": True,
        "/mnt/nfs": True,
    }


def test_collect_drive_snapshot_macos_unchanged(monkeypatch):
    from types import SimpleNamespace
    import psutil
    import atbcmder.ui.file_panel as fp
    from atbcmder.vfs.connection_manager import ConnectionManager

    monkeypatch.setattr(sys, "platform", "darwin")
    fake_parts = [
        SimpleNamespace(device="/dev/disk3s1s1", mountpoint="/", fstype="apfs", opts="ro"),
        SimpleNamespace(device="devfs", mountpoint="/dev", fstype="devfs", opts="rw"),
        SimpleNamespace(device="/dev/disk3s6", mountpoint="/System/Volumes/VM", fstype="apfs", opts="rw"),
        SimpleNamespace(device="/dev/disk3s5", mountpoint="/System/Volumes/Data", fstype="apfs", opts="rw"),
        SimpleNamespace(
            device="/dev/disk5s1",
            mountpoint="/Library/Developer/CoreSimulator/Volumes/iOS_21",
            fstype="apfs",
            opts="ro",
        ),
        SimpleNamespace(device="/dev/disk6s1", mountpoint="/private/var/folders/xx", fstype="apfs", opts="rw"),
        SimpleNamespace(device="/dev/disk4s1", mountpoint="/Volumes/ExternalSSD", fstype="exfat", opts="rw"),
        SimpleNamespace(device="//nas/share", mountpoint="/Volumes/NAS", fstype="smbfs", opts="rw"),
        SimpleNamespace(device="custom", mountpoint="/tmp/custom_mac_mount", fstype="apfs", opts="rw"),
    ]
    monkeypatch.setattr(psutil, "disk_partitions", lambda all=False: fake_parts)
    monkeypatch.setattr(fp, "get_cloud_drives", lambda: [])
    monkeypatch.setattr(ConnectionManager, "list_connections", lambda self: [])
    monkeypatch.setattr(fp, "get_drive_icon", lambda *args, **kwargs: QIcon())

    snapshot = fp.collect_drive_snapshot()
    mounts = [item.data for item in snapshot]
    assert mounts == ["/", "/Volumes/ExternalSSD", "/Volumes/NAS", "/tmp/custom_mac_mount"]
