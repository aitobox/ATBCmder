"""Ejecting removable media and naming volumes on Linux (#425)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from atbcmder.core import volume_eject
from atbcmder.core.volume_eject import Volume, ejectable_volume, linux_eject_commands, linux_mount_info
from atbcmder.utils.drive_utils import linux_volume_label

MOUNTINFO = r"""22 1 8:2 / / rw,relatime shared:1 - ext4 /dev/sda2 rw
23 22 8:1 / /boot/efi rw,relatime shared:2 - vfat /dev/sda1 rw
24 22 0:21 / /home rw,relatime shared:3 - btrfs /dev/sda3 rw,subvol=/home
30 22 7:1 / /snap/core22/123 ro,nodev,relatime shared:9 - squashfs /dev/loop1 ro
41 22 8:17 / /run/media/alice/My\040USB rw,nosuid,nodev shared:40 - vfat /dev/sdb1 rw,uid=1000
42 41 8:18 / /run/media/alice/My\040USB/inner rw shared:41 - ext4 /dev/sdb2 rw
43 22 8:33 / /media/alice/USB rw,nosuid shared:42 - exfat /dev/sdc1 rw
44 22 8:49 / /mnt/usb1 rw shared:43 - ntfs3 /dev/sdd1 rw
45 22 0:50 / /media/alice/share rw shared:44 - cifs //nas/share rw
46 22 0:51 / /mnt/remote rw,nosuid shared:45 - fuse.sshfs alice@host:/srv rw
47 22 8:65 / /var rw shared:46 - xfs /dev/sde1 rw
"""


@pytest.fixture
def mountinfo(tmp_path: Path) -> str:
    path = tmp_path / "mountinfo"
    path.write_text(MOUNTINFO, encoding="utf-8")
    return str(path)


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "linux")


def test_mount_info_unescapes_spaces(mountinfo: str) -> None:
    assert linux_mount_info("/run/media/alice/My USB/photos", mountinfo) == (
        "vfat", "/run/media/alice/My USB", "/dev/sdb1"
    )


def test_mount_info_prefers_the_nested_submount(mountinfo: str) -> None:
    assert linux_mount_info("/run/media/alice/My USB/inner/a.txt", mountinfo)[1] == "/run/media/alice/My USB/inner"


def test_mount_info_does_not_match_a_name_prefix(mountinfo: str) -> None:
    # /mnt/usb10 is not inside /mnt/usb1.
    assert linux_mount_info("/mnt/usb10", mountinfo)[1] == "/"


@pytest.mark.parametrize(
    "path",
    ["/media/alice/USB/docs", "/run/media/alice/My USB", "/mnt/usb1", "/media/alice/share/x"],
)
def test_removable_and_network_mounts_can_be_ejected(linux, mountinfo: str, path: str) -> None:
    volume = ejectable_volume(path, lambda p: linux_mount_info(p, mountinfo))
    assert volume is not None


@pytest.mark.parametrize(
    "path",
    ["/", "/home/alice", "/boot/efi", "/var/log", "/snap/core22/123", "vfs://sftp://host/x", ""],
)
def test_system_mounts_are_not_ejectable(linux, mountinfo: str, path: str) -> None:
    assert ejectable_volume(path, lambda p: linux_mount_info(p, mountinfo)) is None


def test_block_device_unmounts_then_powers_off(linux) -> None:
    volume = Volume("/media/alice/USB", "vfat", "/dev/sdb1")
    unmount, power_off = linux_eject_commands(volume, force=True)
    assert unmount == ["udisksctl", "unmount", "-b", "/dev/sdb1", "--force"]
    assert power_off == ["udisksctl", "power-off", "-b", "/dev/sdb1"]


@pytest.mark.parametrize("fstype", ["cifs", "fuse.sshfs"])
def test_network_and_fuse_mounts_only_unmount(fstype: str) -> None:
    volume = Volume("/mnt/remote", fstype, "alice@host:/srv")
    assert linux_eject_commands(volume, which=lambda name: "/usr/bin/gio") == (
        ["gio", "mount", "-u", "/mnt/remote"], None
    )
    assert linux_eject_commands(volume, which=lambda name: None) == (["umount", "/mnt/remote"], None)


def test_eject_ignores_a_refused_power_off(linux, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return MagicMock(returncode=0 if argv[1] == "unmount" else 1, stdout="", stderr="power-off refused")

    monkeypatch.setattr(volume_eject.subprocess, "run", fake_run)
    ok, _ = volume_eject.eject(Volume("/media/alice/USB", "exfat", "/dev/sdc1"))
    assert ok
    assert [argv[1] for argv in calls] == ["unmount", "power-off"]


def test_eject_reports_a_busy_volume(linux, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return MagicMock(returncode=1, stdout="", stderr="target is busy")

    monkeypatch.setattr(volume_eject.subprocess, "run", fake_run)
    assert volume_eject.eject(Volume("/media/alice/USB", "exfat", "/dev/sdc1")) == (False, "target is busy")
    assert len(calls) == 1


def test_volume_label_from_by_label_links(tmp_path: Path, mountinfo: str) -> None:
    devices = tmp_path / "dev"
    devices.mkdir()
    (devices / "sdb1").touch()
    by_label = tmp_path / "by-label"
    by_label.mkdir()
    (by_label / r"My\x20Stick").symlink_to(devices / "sdb1")
    info = tmp_path / "mountinfo2"
    info.write_text(
        f"41 22 8:17 / /run/media/alice/STICK rw - vfat {devices / 'sdb1'} rw\n", encoding="utf-8"
    )
    assert linux_volume_label("/run/media/alice/STICK", str(by_label), str(info)) == "My Stick"


def test_volume_label_missing_returns_empty(tmp_path: Path, mountinfo: str) -> None:
    assert linux_volume_label("/media/alice/USB", str(tmp_path / "none"), mountinfo) == ""
    assert linux_volume_label("/home", str(tmp_path), mountinfo) == ""
