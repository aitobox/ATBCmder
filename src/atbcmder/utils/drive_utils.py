"""
Drive and Volume Utility Functions.

Provides helper routines to inspect, extract, and format human-friendly volume
names, file system indicators, and native system icons across macOS, Linux, and Windows.
"""

from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QFileInfo
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileIconProvider

from ..core.i18n import tr


_ICON_PROVIDER: Optional[QFileIconProvider] = None


@dataclass
class VolumeInfo:
    """Represents formatted human-friendly volume metadata."""
    mountpoint: str
    short_name: str
    detail_name: str
    fstype: str
    device: str = ""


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
        except Exception:
            pass

    # 3. Linux / generic Unix resolution
    if mountpoint == "/":
        return tr("Root (/)")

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

    Returns a list of VolumeInfo with fstype="Cloud" and deduplicated by real path.
    """
    results: list[VolumeInfo] = []
    seen_realpaths: set[str] = set()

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
            fs_label = tr("Cloud")
            detail_name = f"{short_name} ({path}) · {fs_label}"

            results.append(
                VolumeInfo(
                    mountpoint=path,
                    short_name=short_name,
                    detail_name=detail_name,
                    fstype="Cloud",
                    device=provider,
                )
            )
        except OSError:
            pass

    # 1. macOS specific locations
    if sys.platform == "darwin":
        # iCloud Drive live sync directory
        icloud_path = os.path.expanduser("~/Library/Mobile Documents/com~apple~CloudDocs")
        if os.path.isdir(icloud_path):
            _add_drive(icloud_path, tr("iCloud Drive"))

        # macOS FileProvider CloudStorage directory (macOS 12+)
        cs_dir = os.path.expanduser("~/Library/CloudStorage")
        if os.path.isdir(cs_dir):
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
                pass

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
        p = os.path.expanduser(f"~/{folder_name}")
        if os.path.isdir(p):
            _add_drive(p, label)

    return results

