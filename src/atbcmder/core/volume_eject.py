"""
Eject the volume a panel shows (``cm_Eject``; DC ejects from its drive button menu).

Only volumes mounted under ``/Volumes`` can be ejected: the boot volume and the system
volumes cannot. Network shares are unmounted, other volumes ejected (with their disk) by
``diskutil``, as DC's ``TDarwinFileUtil.unmountAndEject`` does.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from atbcmder.platform.macos_xattr import mount_info

DISKUTIL = "/usr/sbin/diskutil"
TIMEOUT_S = 60
_NETWORK_TYPES = frozenset({"smbfs", "afpfs", "nfs", "webdav", "cifs", "ftp"})

MountInfo = Callable[[str], tuple[str, str, str] | None]


@dataclass(frozen=True)
class Volume:
    mount_point: str
    fstype: str

    @property
    def name(self) -> str:
        return os.path.basename(self.mount_point.rstrip("/")) or self.mount_point

    @property
    def is_network(self) -> bool:
        return self.fstype in _NETWORK_TYPES


def ejectable_volume(path: str, mount: MountInfo = mount_info) -> Volume | None:
    """Return the ejectable volume that holds *path*, or ``None`` (boot volume, VFS, unknown)."""
    if not path or "://" in path:
        return None
    info = mount(path)
    if info is None:
        return None
    fstype, mounted_on, _ = info
    mounted_on = os.path.normpath(mounted_on)
    if os.path.dirname(mounted_on) != "/Volumes":
        return None
    return Volume(mounted_on, fstype)


def eject_command(volume: Volume, force: bool = False) -> list[str]:
    verb = "unmount" if volume.is_network else "eject"
    return [DISKUTIL, verb, *(["force"] if force else []), volume.mount_point]


def eject(volume: Volume, force: bool = False) -> tuple[bool, str]:
    """Run ``diskutil``; returns ``(ok, message)``. Blocks: call it off the GUI thread."""
    try:
        proc = subprocess.run(
            eject_command(volume, force), capture_output=True, text=True, timeout=TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired:
        return False, "diskutil did not answer in time."
    except OSError as exc:
        return False, str(exc)
    output = (proc.stderr or proc.stdout or "").strip()
    return proc.returncode == 0, output


def is_on_volume(path: str, volume: Volume) -> bool:
    if not path or "://" in path:
        return False
    norm = os.path.normpath(path)
    return norm == volume.mount_point or norm.startswith(volume.mount_point + os.sep)
