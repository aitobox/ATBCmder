"""Tests for drive_utils.is_network_path and its Linux mount-table lookup."""
from __future__ import annotations

import os

import pytest

from atbcmder.utils import drive_utils
from atbcmder.utils.drive_utils import is_network_path

_MOUNTS = r"""
/dev/sda1 / ext4 rw 0 0
srv:/x /mnt/nas nfs4 rw 0 0
//srv/share /mnt/My\040Share cifs rw 0 0
me@host: /home/me/remote fuse.sshfs rw 0 0
gvfsd-fuse /run/user/1000/gvfs fuse.gvfsd-fuse rw 0 0
/dev/sdb1 /mnt/nas/local ext4 rw 0 0
srv:/y /mnt/over nfs rw 0 0
/dev/sdc1 /mnt/over ext4 rw 0 0
short line
"""


@pytest.fixture
def mounts(tmp_path, monkeypatch) -> str:
    path = tmp_path / "mounts"
    path.write_text(_MOUNTS)
    monkeypatch.setattr(drive_utils, "_mount_table_cache", None)
    monkeypatch.setattr(drive_utils.sys, "platform", "linux")
    # The macOS statfs branch must not answer for these made-up paths.
    monkeypatch.setattr(drive_utils, "is_network_filesystem", lambda p: p.startswith("smb://"))
    monkeypatch.setattr(drive_utils.os.path, "realpath", lambda p: p)
    return str(path)


@pytest.mark.parametrize(("path", "expected"), [
    ("/home/me/file.txt", False),
    ("/mnt/nas/a/b.mp4", True),
    ("/mnt/nas", True),
    ("/mnt/nasty/file", False),
    ("/mnt/nas/local/file", False),
    ("/mnt/My Share/doc.txt", True),
    ("/home/me/remote/x", True),
    ("/run/user/1000/gvfs/smb-share/x", True),
    ("/mnt/over/file", False),
    ("smb://srv/share", True),
    ("", False),
])
def test_linux_mount_lookup(mounts, path, expected) -> None:
    assert is_network_path(path, mounts) is expected


def test_symlinked_folder_on_network_mount(mounts, monkeypatch) -> None:
    monkeypatch.setattr(
        drive_utils.os.path, "realpath", lambda p: p.replace("/home/me/link", "/mnt/nas/dir"))
    assert is_network_path("/home/me/link/file.txt", mounts) is True


def test_mount_table_is_cached_then_refreshed(mounts, monkeypatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(drive_utils.time, "monotonic", lambda: clock[0])
    assert is_network_path("/data/x", mounts) is False
    with open(mounts, "a") as fh:
        fh.write("srv:/d /data nfs rw 0 0\n")
    assert is_network_path("/data/x", mounts) is False
    clock[0] += drive_utils._MOUNT_TABLE_TTL + 1
    assert is_network_path("/data/x", mounts) is True


def test_missing_mounts_file_is_local(mounts) -> None:
    assert is_network_path("/x/y", mounts + os.sep + "missing") is False
