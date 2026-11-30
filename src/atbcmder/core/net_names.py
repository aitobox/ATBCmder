"""
Network names of files (``cm_CopyNetNamesToClip``).

DC copies UNC names on Windows and reports "not supported" elsewhere. On macOS a file on a
mounted share has a natural network name: the share URL plus the path below the mount point,
for example ``/Volumes/Projects/a.txt`` on ``//alice@nas/Projects`` becomes
``smb://nas/Projects/a.txt``. Files in a network panel (``vfs://sftp://host/...``) already
carry their URL.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from urllib.parse import quote

from atbcmder.platform.macos_xattr import mount_info

MountInfo = Callable[[str], tuple[str, str, str] | None]

_SHARE_SCHEMES = {"smbfs": "smb", "afpfs": "afp", "cifs": "smb"}


def _strip_user(authority: str) -> str:
    """``alice;WORKGROUP@nas`` -> ``nas`` (credentials never go to the clipboard)."""
    return authority.rsplit("@", 1)[-1]


def network_name(path: str, mount: MountInfo = mount_info) -> str | None:
    """Return the network URL of *path*, or ``None`` when it is on a local volume."""
    if not path:
        return None
    if path.startswith("vfs://"):
        inner = path[len("vfs://"):]
        return inner if "://" in inner else None
    info = mount(path)
    if info is None:
        return None
    fstype, mounted_on, mounted_from = info
    rel = os.path.relpath(os.path.abspath(path), mounted_on) if mounted_on else ""
    rel = "" if rel == "." else rel
    suffix = "/" + quote(rel, safe="/") if rel else ""

    if fstype in _SHARE_SCHEMES and mounted_from.startswith("//"):
        host, _, share = mounted_from[2:].partition("/")
        base = f"{_SHARE_SCHEMES[fstype]}://{_strip_user(host)}"
        return base + ("/" + quote(share, safe="/") if share else "") + suffix
    if fstype == "nfs" and ":" in mounted_from:
        host, _, export = mounted_from.partition(":")
        return f"nfs://{host}{quote(export, safe='/')}" + suffix
    if fstype == "webdav" and "://" in mounted_from:
        return mounted_from.rstrip("/") + suffix
    return None


def network_names(paths: list[str], mount: MountInfo = mount_info) -> list[str]:
    """Network URLs of *paths* (local ones left out), looking each folder's volume up once."""
    cache: dict[str, tuple[str, str, str] | None] = {}

    def cached(path: str) -> tuple[str, str, str] | None:
        folder = os.path.dirname(os.path.abspath(path))
        if folder not in cache:
            cache[folder] = mount(path)
        return cache[folder]

    return [name for name in (network_name(p, cached) for p in paths) if name]
