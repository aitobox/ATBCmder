"""
Eject the volume a panel shows (``cm_Eject``; DC ejects from its drive button menu).

macOS: only volumes mounted under ``/Volumes`` can be ejected: the boot volume and the
system volumes cannot. Network shares are unmounted, other volumes ejected (with their
disk) by ``diskutil``, as DC's ``TDarwinFileUtil.unmountAndEject`` does.

Linux: removable media mounted under ``/media``, ``/run/media`` or ``/mnt`` are unmounted
with ``udisksctl`` and their drive powered off; network and FUSE mounts are unmounted
with ``gio mount -u`` (or ``umount``).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

from atbcmder.platform.macos_xattr import mount_info

DISKUTIL = "/usr/sbin/diskutil"
TIMEOUT_S = 60
_NETWORK_TYPES = frozenset({"smbfs", "afpfs", "nfs", "webdav", "cifs", "ftp"})
_LINUX_NETWORK_TYPES = frozenset({"cifs", "smb3", "nfs", "nfs4", "davfs", "9p"})
_LINUX_EJECTABLE_ROOTS = ("/media", "/run/media", "/mnt")
UDISKSCTL = "udisksctl"

MountInfo = Callable[[str], tuple[str, str, str] | None]


@dataclass(frozen=True)
class Volume:
    mount_point: str
    fstype: str
    device: str = ""

    @property
    def name(self) -> str:
        return os.path.basename(self.mount_point.rstrip("/")) or self.mount_point

    @property
    def is_network(self) -> bool:
        return self.fstype in _NETWORK_TYPES or self.fstype in _LINUX_NETWORK_TYPES

    @property
    def is_fuse(self) -> bool:
        return self.fstype.startswith("fuse")


_OCTAL_ESCAPE = re.compile(r"\\([0-7]{3})")


def _unescape_mount_field(field: str) -> str:
    """Undo the kernel's octal escapes (``\\040`` is a space) in a mountinfo field."""
    return _OCTAL_ESCAPE.sub(lambda m: chr(int(m.group(1), 8)), field)


def linux_mount_info(path: str, mountinfo_path: str = "/proc/self/mountinfo") -> tuple[str, str, str] | None:
    """Return ``(fstype, mount_point, source)`` of the mount holding *path* on Linux.

    Reads ``/proc/self/mountinfo`` and picks the longest mount point that contains
    *path*, so nested submounts win over their parents.
    """
    if not path or "://" in path:
        return None
    target = os.path.normpath(os.path.abspath(path))
    try:
        with open(mountinfo_path, encoding="utf-8", errors="surrogateescape") as handle:
            lines = handle.readlines()
    except OSError:
        return None
    best: tuple[str, str, str] | None = None
    for line in lines:
        head, sep, tail = line.rstrip("\n").partition(" - ")
        if not sep:
            continue
        fields = head.split()
        rest = tail.split()
        if len(fields) < 5 or len(rest) < 2:
            continue
        mount_point = _unescape_mount_field(fields[4])
        inside = target == mount_point or target.startswith(mount_point.rstrip("/") + "/")
        if not inside:
            continue
        if best is None or len(mount_point) >= len(best[1]):
            best = (rest[0], mount_point, _unescape_mount_field(rest[1]))
    return best


def _is_linux_removable_mount(mount_point: str) -> bool:
    for root in _LINUX_EJECTABLE_ROOTS:
        if mount_point.startswith(root + "/") and mount_point != root:
            return True
    return False


def ejectable_volume(path: str, mount: MountInfo | None = None) -> Volume | None:
    """Return the ejectable volume that holds *path*, or ``None`` (boot volume, VFS, unknown)."""
    if not path or "://" in path:
        return None
    linux = sys.platform.startswith("linux")
    if mount is None:
        mount = linux_mount_info if linux else mount_info
    info = mount(path)
    if info is None:
        return None
    fstype, mounted_on, source = info
    mounted_on = os.path.normpath(mounted_on)
    if linux:
        if not _is_linux_removable_mount(mounted_on):
            return None
        return Volume(mounted_on, fstype, source)
    if os.path.dirname(mounted_on) != "/Volumes":
        return None
    return Volume(mounted_on, fstype)


def eject_command(volume: Volume, force: bool = False) -> list[str]:
    verb = "unmount" if volume.is_network else "eject"
    return [DISKUTIL, verb, *(["force"] if force else []), volume.mount_point]


def linux_eject_commands(
    volume: Volume, force: bool = False, which: Callable[[str], str | None] | None = None
) -> tuple[list[str], list[str] | None]:
    """Return ``(unmount, power_off)`` argv lists for *volume* on Linux.

    Block devices go through ``udisksctl`` (no root needed for removable media) and
    their drive is powered off afterwards; network and FUSE mounts are only unmounted.
    """
    which = which or shutil.which
    if volume.is_network or volume.is_fuse or not volume.device.startswith("/dev/"):
        if which("gio"):
            return ["gio", "mount", "-u", volume.mount_point], None
        return ["umount", volume.mount_point], None
    unmount = [UDISKSCTL, "unmount", "-b", volume.device, *(["--force"] if force else [])]
    return unmount, [UDISKSCTL, "power-off", "-b", volume.device]


def _run(argv: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return 1, f"{argv[0]} did not answer in time."
    except OSError as exc:
        return 1, str(exc)
    return proc.returncode, (proc.stderr or proc.stdout or "").strip()


def _eject_linux(volume: Volume, force: bool) -> tuple[bool, str]:
    unmount, power_off = linux_eject_commands(volume, force)
    code, message = _run(unmount)
    if code != 0:
        return False, message
    if power_off is not None:
        # Card readers and some hubs refuse power-off; the volume is already unmounted.
        _run(power_off)
    return True, message


def eject(volume: Volume, force: bool = False) -> tuple[bool, str]:
    """Run ``diskutil`` (macOS) or ``udisksctl`` (Linux); returns ``(ok, message)``.

    Blocks: call it off the GUI thread.
    """
    if sys.platform.startswith("linux"):
        return _eject_linux(volume, force)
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
