"""
Drive and Volume Utility Functions.

Provides helper routines to inspect, extract, and format human-friendly volume
names, file system indicators, and native system icons across macOS, Linux, and Windows.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

from PySide6.QtCore import QFileInfo
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileIconProvider

from ..core.i18n import tr
from ..platform.macos_sandbox import is_dir_readable, is_sandboxed
from ..platform.macos_xattr import is_network_filesystem
from .path_utils import expand_user


_ICON_PROVIDER: Optional[QFileIconProvider] = None


@dataclass
class VolumeInfo:
    """Represents formatted human-friendly volume metadata."""
    mountpoint: str
    short_name: str
    detail_name: str
    fstype: str
    device: str = ""
    accessible: bool = True


def format_fs_type(fstype: str) -> str:
    """
    Format internal filesystem identifiers into standardized, clean display names.
    e.g. 'apfs' -> 'APFS', 'smbfs' -> 'SMB', 'exfat' -> 'ExFAT'.
    """
    if not fstype:
        return ""
    fs_lower = fstype.strip().lower()
    mapping = {
        "apfs": "APFS",
        "smbfs": "SMB",
        "cifs": "SMB",
        "nfs": "NFS",
        "afp": "AFP",
        "exfat": "ExFAT",
        "msdos": "FAT32",
        "fat32": "FAT32",
        "vfat": "FAT32",
        "fat": "FAT",
        "ntfs": "NTFS",
        "ext4": "EXT4",
        "ext3": "EXT3",
        "ext2": "EXT2",
        "btrfs": "Btrfs",
        "zfs": "ZFS",
        "hfs": "HFS+",
        "hfsplus": "HFS+",
    }
    return mapping.get(fs_lower, fstype.upper())


_NETWORK_FS_TYPES: frozenset[str] = frozenset({
    "smbfs",
    "cifs",
    "smb3",
    "nfs",
    "nfs4",
    "afp",
    "afpfs",
    "davfs",
    "sshfs",
    "fuse.sshfs",
    "fuse.davfs",
    "fuse.smbnetfs",
    "fuse.curlftpfs",
    "9p",
    "ceph",
    "glusterfs",
    "lustre",
    "afs",
    "ncpfs",
})

_LINUX_USER_FS_TYPES: frozenset[str] = _NETWORK_FS_TYPES | frozenset({
    "zfs",
    "virtiofs",
    "fuse.rclone",
    "fuse.s3fs",
    "fuse.gocryptfs",
    "fuse.encfs",
    "fuse.cryfs",
    "fuse.mergerfs",
})

_LINUX_IGNORE_FS_TYPES: frozenset[str] = frozenset({
    "sysfs",
    "proc",
    "devtmpfs",
    "devpts",
    "tmpfs",
    "ramfs",
    "securityfs",
    "cgroup",
    "cgroup2",
    "pstore",
    "bpf",
    "tracefs",
    "debugfs",
    "mqueue",
    "hugetlbfs",
    "fusectl",
    "configfs",
    "binfmt_misc",
    "nsfs",
    "efivarfs",
    "autofs",
    "rpc_pipefs",
    "nfsd",
    "selinuxfs",
    "xenfs",
    "resctrl",
    "overlay",
    "overlayfs",
    "squashfs",
    "erofs",
    "devfs",
    "nullfs",
    "synthfs",
    "devicefs",
    "fuse.portal",
    "fuse.gvfsd-fuse",
    "fuse.snapfuse",
    "fuse.rofiles-fuse",
    "fuse.revokefs-fuse",
})

_LINUX_IGNORE_MOUNT_ROOTS: tuple[str, ...] = (
    "/sys",
    "/proc",
    "/dev",
    "/snap",
    "/boot",
    "/efi",
    "/recovery",
    "/tmp",
    "/.snapshots",
    "/var/lib/docker",
    "/var/lib/containerd",
    "/var/lib/containers",
    "/var/lib/kubelet",
    "/var/lib/snapd",
    "/var/lib/flatpak",
    "/var/lib/lxc",
    "/var/lib/lxd",
    "/var/snap",
    "/var/run",
    "/var/lock",
    "/var/tmp",
    "/var/cache",
    "/var/log",
)

_LINUX_USER_MOUNT_ROOTS: tuple[str, ...] = (
    "/media",
    "/run/media",
    "/mnt",
)


def _is_under_root(mountpoint: str, root: str) -> bool:
    return mountpoint == root or mountpoint.startswith(root + "/")


def is_network_fstype(fstype: str) -> bool:
    """Return True when *fstype* represents a network-backed filesystem."""
    return bool(fstype) and fstype.strip().lower() in _NETWORK_FS_TYPES


# FUSE mounts backed by a remote service. They stay out of _NETWORK_FS_TYPES,
# which also decides how the Drive List groups and labels a volume.
_REMOTE_FUSE_FS_TYPES: frozenset[str] = frozenset({
    "fuse.rclone",
    "fuse.s3fs",
    "fuse.gcsfuse",
    "fuse.gvfsd-fuse",
    "fuse.glusterfs",
    "fuse.ceph",
    "fuse.ceph-fuse",
    "fuse.juicefs",
})

_MOUNT_TABLE_TTL = 5.0  # seconds
_MOUNT_ESCAPE_RE = re.compile(r"\\([0-7]{3})")
# (mounts file, monotonic read time, {mountpoint: fstype})
_mount_table_cache: tuple[str, float, dict[str, str]] | None = None


def _linux_mount_table(mounts_path: str) -> dict[str, str]:
    """Return ``{mountpoint: fstype}`` from *mounts_path*, memoized briefly."""
    global _mount_table_cache
    now = time.monotonic()
    cached = _mount_table_cache
    if cached is not None and cached[0] == mounts_path and now - cached[1] < _MOUNT_TABLE_TTL:
        return cached[2]
    table: dict[str, str] = {}
    try:
        with open(mounts_path, encoding="utf-8", errors="surrogateescape") as fh:
            for line in fh:
                fields = line.split()
                if len(fields) < 3:
                    continue
                # The kernel writes spaces, tabs and backslashes as octal escapes.
                mountpoint = _MOUNT_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 8)), fields[1])
                table[mountpoint] = fields[2]  # a later mount hides an earlier one
    except OSError as exc:
        logger.debug("Cannot read %s: %s", mounts_path, exc)
    _mount_table_cache = (mounts_path, now, table)
    return table


def _is_linux_network_mount(path: str, mounts_path: str) -> bool:
    table = _linux_mount_table(mounts_path)
    current = os.path.normpath(path)
    while True:
        fstype = table.get(current)
        if fstype is not None:
            return is_network_fstype(fstype) or fstype.strip().lower() in _REMOTE_FUSE_FS_TYPES
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def is_network_path(path: str, mounts_path: str = "/proc/mounts") -> bool:
    """Return True if *path* is a remote URI or lives on a network mount.

    Extends :func:`is_network_filesystem` (URI schemes, macOS ``statfs``) with
    the Linux mount table. The path as written is checked before its folder is
    resolved, so a stale mount is recognized without touching it.
    """
    if is_network_filesystem(path):
        return True
    if not path or not sys.platform.startswith("linux"):
        return False
    absolute = os.path.abspath(path)
    if _is_linux_network_mount(absolute, mounts_path):
        return True
    folder, name = os.path.split(absolute)
    return _is_linux_network_mount(os.path.join(os.path.realpath(folder), name), mounts_path)


def should_include_linux_mount(
    mountpoint: str,
    fstype: str,
    device: str = "",
    opts: str = "",
) -> bool:
    """Return True if a Linux mount belongs in the user-facing Drive List.

    Keeps the root filesystem, real local data partitions, removable media
    (``/media/*``, ``/run/media/*``), and mounted network/user shares while
    filtering kernel pseudo-filesystems, Snap loop mounts, container overlays,
    boot partitions, and internal ``/run/*`` mounts.
    """
    if not mountpoint:
        return False

    mp = os.path.normpath(mountpoint)
    if mp == "/":
        return True

    if opts and "x-gvfs-hide" in opts.split(","):
        return False

    in_user_mount_root = any(_is_under_root(mp, root) for root in _LINUX_USER_MOUNT_ROOTS)

    if _is_under_root(mp, "/run") and not _is_under_root(mp, "/run/media"):
        return False

    if any(_is_under_root(mp, root) for root in _LINUX_IGNORE_MOUNT_ROOTS):
        return False

    fs = fstype.strip().lower()
    if fs in _LINUX_IGNORE_FS_TYPES or fs.startswith("fuse.appimage"):
        return False

    if fs in _LINUX_USER_FS_TYPES:
        return True

    if in_user_mount_root and mp not in _LINUX_USER_MOUNT_ROOTS:
        return True

    dev = device.strip()
    if dev.startswith("/dev/"):
        if dev.startswith("/dev/loop") or dev == "/dev/fuse":
            return False
        return True

    return False


# displayNameAtPath_ costs ~20 ms per call and both panels resolve every
# mount at startup, so results are memoized briefly.
_DISPLAY_NAME_TTL = 5.0
_display_name_cache: dict[str, tuple[float, str]] = {}


def clear_drive_cache() -> None:
    """Forget memoized volume display names (e.g. after a mount change)."""
    _display_name_cache.clear()


def _cocoa_display_name(mountpoint: str) -> str:
    """Return NSFileManager's display name for *mountpoint* ('' on failure)."""
    now = time.monotonic()
    cached = _display_name_cache.get(mountpoint)
    if cached is not None and now - cached[0] < _DISPLAY_NAME_TTL:
        return cached[1]
    name_str = ""
    try:
        from Foundation import NSFileManager
        display_name = NSFileManager.defaultManager().displayNameAtPath_(mountpoint)
        if display_name:
            name_str = str(display_name).strip()
    except Exception:
        name_str = ""
    _display_name_cache[mountpoint] = (now, name_str)
    return name_str


def _unescape_udev_label(name: str) -> str:
    """Undo udev's ``\\xNN`` escapes in a ``/dev/disk/by-label`` entry (``\\x20`` is a space)."""
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), name)


def linux_volume_label(
    mountpoint: str,
    by_label_dir: str = "/dev/disk/by-label",
    mountinfo_path: str = "/proc/self/mountinfo",
) -> str:
    """Return the filesystem label of the device mounted at *mountpoint*, or ``""``."""
    from atbcmder.core.volume_eject import linux_mount_info

    info = linux_mount_info(mountpoint, mountinfo_path)
    if info is None or os.path.normpath(info[1]) != os.path.normpath(mountpoint):
        return ""
    device = info[2]
    if not device.startswith("/"):  # network shares and FUSE sources have no device node
        return ""
    try:
        real_device = os.path.realpath(device)
        entries = os.listdir(by_label_dir)
    except OSError:
        return ""
    for entry in entries:
        try:
            target = os.path.realpath(os.path.join(by_label_dir, entry))
        except OSError:
            continue
        if target == real_device:
            return _unescape_udev_label(entry)
    return ""


def get_native_volume_name(mountpoint: str) -> str:
    """
    Obtain the native, human-friendly volume name for a mountpoint path.
    On macOS: uses Cocoa NSFileManager.displayNameAtPath (e.g. '/' -> 'Macintosh HD').
    On other platforms: falls back to volume label or directory basename.
    """
    if not mountpoint:
        return tr("Drive")

    # 1. macOS native resolution via Cocoa NSFileManager
    if sys.platform == "darwin":
        name_str = _cocoa_display_name(mountpoint)
        if name_str and name_str != "/":
            return name_str

        # Fallbacks for macOS
        if mountpoint == "/":
            return "Macintosh HD"
        if mountpoint.startswith("/Volumes/"):
            clean = mountpoint[len("/Volumes/"):].rstrip("/")
            if clean:
                return clean

    # 2. Windows volume label resolution
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            vol_buf = ctypes.create_unicode_buffer(1024)
            fs_buf = ctypes.create_unicode_buffer(1024)
            root = mountpoint if mountpoint.endswith("\\") else mountpoint + "\\"
            if kernel32.GetVolumeInformationW(root, vol_buf, ctypes.sizeof(vol_buf), None, None, None, fs_buf, ctypes.sizeof(fs_buf)):
                vol_label = vol_buf.value.strip()
                drive_letter = mountpoint.rstrip("\\")
                if vol_label:
                    return f"{vol_label} ({drive_letter})"
                return drive_letter
        except Exception as exc:
            logger.debug("Windows volume label lookup failed for %s: %s", mountpoint, exc)

    # 3. Linux / generic Unix resolution
    if mountpoint == "/":
        return tr("Root (/)")

    if sys.platform.startswith("linux"):
        label = linux_volume_label(mountpoint)
        if label:
            return label

    base = os.path.basename(mountpoint.rstrip("/\\"))
    return base if base else mountpoint


def get_volume_info(mountpoint: str, device: str = "", fstype: str = "") -> VolumeInfo:
    """
    Assemble complete two-state volume metadata.
    - short_name: Concise name for toolbar display (e.g. 'Macintosh HD', 'NASPool')
    - detail_name: Detailed name for dropdown menu (e.g. 'Macintosh HD (/) · APFS')
    """
    vol_name = get_native_volume_name(mountpoint)
    fs_formatted = format_fs_type(fstype)

    # Construct detailed text with mountpoint and filesystem format
    if fs_formatted:
        detail_name = f"{vol_name} ({mountpoint}) · {fs_formatted}"
    elif mountpoint and mountpoint != vol_name:
        detail_name = f"{vol_name} ({mountpoint})"
    else:
        detail_name = vol_name

    return VolumeInfo(
        mountpoint=mountpoint,
        short_name=vol_name,
        detail_name=detail_name,
        fstype=fs_formatted,
        device=device,
    )


def get_drive_icon(path: str = "", is_network: bool = False) -> QIcon:
    """
    Obtain a native system drive icon using QFileIconProvider.
    Uses Network icon for remote mounts, native volume icon for existing paths,
    and fallback generic Drive icon.
    """
    global _ICON_PROVIDER
    if _ICON_PROVIDER is None:
        _ICON_PROVIDER = QFileIconProvider()

    if is_network:
        return _ICON_PROVIDER.icon(QFileIconProvider.IconType.Network)

    if path and os.path.exists(path):
        icon = _ICON_PROVIDER.icon(QFileInfo(path))
        if not icon.isNull():
            return icon

    return _ICON_PROVIDER.icon(QFileIconProvider.IconType.Drive)


_ARCHIVE_SNAPSHOT_PATTERN = re.compile(
    r"\(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}.*?\)|(?:\barchive\b|\bbackup\b)",
    re.IGNORECASE,
)


def _detect_cloud_provider(name: str, path: str) -> str:
    """Infer the cloud provider identifier from directory name or path."""
    combined = (name + " " + path).lower()
    if "icloud" in combined:
        return "icloud"
    if "onedrive" in combined:
        return "onedrive"
    if "dropbox" in combined:
        return "dropbox"
    if "google" in combined or "gdrive" in combined:
        return "gdrive"
    if "box" in combined:
        return "box"
    if "nextcloud" in combined:
        return "nextcloud"
    if "owncloud" in combined:
        return "owncloud"
    return "cloud"


# Cloud sync clients whose FileProvider domains live under ~/Library/CloudStorage.
# Used to show identifiable placeholders when that folder is not yet readable
# inside the App Sandbox (issue #187).
_CLOUD_APPS: tuple[tuple[str, str, str], ...] = (
    ("onedrive", "OneDrive.app", "OneDrive"),
    ("dropbox", "Dropbox.app", "Dropbox"),
    ("gdrive", "Google Drive.app", "Google Drive"),
    ("box", "Box.app", "Box"),
)
_APPLICATION_DIRS: tuple[str, ...] = ("/Applications", "~/Applications")


def _installed_cloud_apps() -> list[tuple[str, str]]:
    """Return ``(provider, label)`` for cloud sync apps installed on this Mac."""
    found: list[tuple[str, str]] = []
    for provider, bundle, label in _CLOUD_APPS:
        for app_dir in _APPLICATION_DIRS:
            try:
                if os.path.isdir(os.path.join(expand_user(app_dir), bundle)):
                    found.append((provider, label))
                    break
            except OSError:
                continue
    return found


def get_cloud_drives() -> list[VolumeInfo]:
    """
    Detect locally synced cloud storage drives across macOS, Windows, and Linux.

    Supports:
    - macOS:
      - iCloud Drive (~/Library/Mobile Documents/com~apple~CloudDocs)
      - FileProvider domains (~/Library/CloudStorage/*, e.g. OneDrive, Dropbox, Google Drive, Box)
      - Common home folder sync directories (~/OneDrive, ~/Dropbox, etc.)
    - Windows:
      - %OneDrive%, %OneDriveConsumer%, %OneDriveCommercial%
      - %UserProfile%/Dropbox, %UserProfile%/iCloudDrive, etc.
    - Linux:
      - ~/Dropbox, ~/Nextcloud, ~/ownCloud

    ``~`` always resolves to the real user home, even inside the macOS App
    Sandbox. Entries the sandbox cannot read yet are returned with
    ``accessible=False`` so the UI can offer to grant access; when
    ``~/Library/CloudStorage`` itself is unreadable, installed cloud apps are
    reported as placeholders pointing at that folder.

    Returns a list of VolumeInfo with fstype="Cloud" and deduplicated by real path.
    """
    results: list[VolumeInfo] = []
    seen_realpaths: set[str] = set()

    def _make_info(path: str, short_name: str, provider: str, accessible: bool) -> VolumeInfo:
        detail_name = f"{short_name} ({path}) · {tr('Cloud')}"
        return VolumeInfo(
            mountpoint=path,
            short_name=short_name,
            detail_name=detail_name,
            fstype="Cloud",
            device=provider,
            accessible=accessible,
        )

    def _add_drive(path: str, default_name: str = "") -> None:
        try:
            if not os.path.isdir(path):
                return
            real_p = os.path.realpath(path)
            if real_p in seen_realpaths:
                return
            seen_realpaths.add(real_p)

            native_name = get_native_volume_name(path)
            if native_name and native_name != "com~apple~CloudDocs" and not native_name.startswith("/"):
                short_name = native_name
            else:
                short_name = default_name or tr("Cloud Drive")

            provider = _detect_cloud_provider(short_name, path)
            results.append(_make_info(path, short_name, provider, is_dir_readable(path)))
        except OSError:
            pass

    cs_dir = ""
    cs_readable = True

    # 1. macOS specific locations
    if sys.platform == "darwin":
        # iCloud Drive live sync directory
        icloud_path = expand_user("~/Library/Mobile Documents/com~apple~CloudDocs")
        if os.path.isdir(icloud_path):
            _add_drive(icloud_path, tr("iCloud Drive"))

        # macOS FileProvider CloudStorage directory (macOS 12+)
        cs_dir = expand_user("~/Library/CloudStorage")
        cs_readable = is_dir_readable(cs_dir)
        if cs_readable:
            try:
                for entry in sorted(os.listdir(cs_dir)):
                    if entry.startswith("."):
                        continue
                    if _ARCHIVE_SNAPSHOT_PATTERN.search(entry):
                        continue
                    entry_path = os.path.join(cs_dir, entry)
                    if os.path.isdir(entry_path):
                        _add_drive(entry_path, entry)
            except OSError:
                cs_readable = False

    # 2. Windows specific locations
    elif sys.platform == "win32":
        for env_var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            val = os.environ.get(env_var)
            if val and os.path.isdir(val):
                _add_drive(val, os.path.basename(val) or "OneDrive")

    # 3. Standard user home directories (cross-platform fallback)
    home_sync_names = [
        ("OneDrive", "OneDrive"),
        ("Dropbox", "Dropbox"),
        ("Google Drive", "Google Drive"),
        ("Nextcloud", "Nextcloud"),
        ("ownCloud", "ownCloud"),
        ("iCloudDrive", tr("iCloud Drive")),
    ]
    for folder_name, label in home_sync_names:
        p = expand_user(f"~/{folder_name}")
        if os.path.isdir(p):
            _add_drive(p, label)

    # 4. Sandbox placeholders: CloudStorage exists but cannot be listed yet.
    if sys.platform == "darwin" and cs_dir and not cs_readable and is_sandboxed():
        known = {d.device for d in results}
        for provider, label in _installed_cloud_apps():
            if provider not in known:
                known.add(provider)
                results.append(_make_info(cs_dir, label, provider, False))

    return results
