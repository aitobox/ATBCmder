"""
Drive and Volume Utility Functions.

Provides helper routines to inspect, extract, and format human-friendly volume
names, file system indicators, and native system icons across macOS, Linux, and Windows.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QFileInfo
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileIconProvider

from ..locale import tr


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
        try:
            from Foundation import NSFileManager
            fm = NSFileManager.defaultManager()
            display_name = fm.displayNameAtPath_(mountpoint)
            if display_name:
                name_str = str(display_name).strip()
                if name_str and name_str != "/":
                    return name_str
        except Exception:
            pass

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
