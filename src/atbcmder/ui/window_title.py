"""Main window title built from the active panel's side badge and folder (issue #453).

Apple's HIG asks windows not to be titled with the app name, so the title
reads "[<side>] <folder>" (matching the macOS title bar proxy icon). Network
locations never show user names or passwords, and long names are shortened
in the middle.
"""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from ..core.i18n import tr

#: Longest folder name shown in the title before it is shortened.
MAX_NAME_CHARS = 40
_URL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


def _strip_userinfo(url: str) -> str:
    """Remove ``user:password@`` from a URL without otherwise changing it."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return re.sub(r"//[^/@]*@", "//", url, count=1)
    if "@" not in parts.netloc:
        return url
    host = parts.netloc.rsplit("@", 1)[1]
    return url.replace(parts.netloc, host, 1)


def _shorten(name: str, limit: int = MAX_NAME_CHARS) -> str:
    if len(name) <= limit:
        return name
    keep = limit - 1
    head = (keep + 1) // 2
    tail = keep - head
    return f"{name[:head]}…{name[-tail:]}" if tail else f"{name[:head]}…"


def is_local_folder(path: str) -> bool:
    """True for a plain folder on this computer (not an archive, network or search path)."""
    return bool(path) and not _URL_RE.match(path) and os.path.isabs(path)


def folder_title(path: str) -> str:
    """Short, credential-free name of the folder at *path*."""
    if not path:
        return ""
    if path.startswith("search://"):
        return tr("Search Results")
    if path.startswith("vfs://"):
        inner = path[len("vfs://"):]
        if _URL_RE.match(inner):
            path = inner
        else:
            # Archive paths: vfs://{archive}/{child}; the last segment names the folder.
            name = inner.rstrip("/").rsplit("/", 1)[-1]
            return _shorten(name or inner)
    if _URL_RE.match(path):
        clean = _strip_userinfo(path).rstrip("/")
        parts = urlsplit(clean)
        name = parts.path.rstrip("/").rsplit("/", 1)[-1] if parts.path.strip("/") else ""
        return _shorten(name or parts.hostname or clean)
    clean = path.rstrip(os.sep) or os.sep
    name = os.path.basename(clean) or clean
    return _shorten(name)


def window_title(active_path: str, active_side: str = "") -> str:
    """Title for the main window: active panel side badge and folder, or the app name."""
    name = folder_title(active_path)
    if not name:
        return tr("ATBCmder")
    side_label = {
        "left": tr("Left"),
        "right": tr("Right"),
    }.get(active_side)
    if side_label:
        return f"[{side_label}] {name}"
    return name
