"""
macOS Finder color label tag reading.

Provides a read-only interface to macOS Finder color tags using the official
``NSWorkspace.tagsForItemAtURL`` API (macOS 10.9+). This approach is fully
compatible with the App Store sandbox — it works for any file the application
has read access to, without requiring raw xattr access or special entitlements.

Color tags are stored by macOS in the ``com.apple.metadata:_kMDItemUserTags``
extended attribute as a binary plist, but this module intentionally uses the
higher-level ``NSWorkspace`` API for stability and sandbox compliance.

On non-macOS platforms, or when PyObjC is unavailable, all functions return
empty results (``[]`` / ``None``) — no exceptions are raised to callers.

Read-only: tag writing is not implemented here. See issue #23 (backlog).
"""
from __future__ import annotations

import sys
from typing import Sequence

# ---------------------------------------------------------------------------
# Canonical Finder color tag definitions
# ---------------------------------------------------------------------------

#: Mapping of Finder tag name → canonical (R, G, B) display color.
#: Colors match the macOS Ventura / Sonoma Finder sidebar color swatches.
MACOS_FINDER_TAGS: dict[str, tuple[int, int, int]] = {
    "Red":    (255,  81,  81),
    "Orange": (255, 147,   0),
    "Yellow": (255, 214,  10),
    "Green":  ( 41, 201,  64),
    "Blue":   (  0, 122, 255),
    "Purple": (155,  89, 182),
    "Gray":   (142, 142, 147),
}

#: Finder's canonical display/sort order — matches the Finder sidebar
#: top-to-bottom order (Red first, Gray last).
MACOS_FINDER_TAG_ORDER: list[str] = [
    "Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"
]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _is_vfs_path(path: str) -> bool:
    """Return True if path is a virtual filesystem URI (vfs://, smb://, etc.)."""
    return path.startswith(("vfs://", "smb://", "sftp://", "ftp://", "nfs://"))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_color_tags(path: str) -> list[str]:
    """Return the list of Finder color tag names for the file at *path*.

    Uses ``NSWorkspace.tagsForItemAtURL_error_`` (App Store sandbox compatible).

    Returns an empty list ``[]`` — never raises — for any of:
    - Non-macOS platform (``sys.platform != "darwin"``).
    - PyObjC / AppKit not installed (``ImportError``).
    - Virtual filesystem paths (``vfs://``, ``smb://``, etc.).
    - File not found, permission denied, or any other OS / runtime error.
    - Untagged files (NSWorkspace returns ``None`` or ``[]``).

    Args:
        path: Absolute filesystem path to the file or directory.

    Returns:
        List of Finder tag name strings (e.g. ``["Red", "Green"]``).
        May include custom user-created tag names not in
        :data:`MACOS_FINDER_TAGS`.
    """
    if sys.platform != "darwin":
        return []

    if _is_vfs_path(path):
        return []

    try:
        from Foundation import NSURL, NSURLTagNamesKey  # type: ignore[import]

        url = NSURL.fileURLWithPath_(path)
        success, tags, _error = url.getResourceValue_forKey_error_(None, NSURLTagNamesKey, None)
        if success and tags:
            return list(tags)
        return []
    except Exception:  # noqa: BLE001 — never propagate to caller
        return []


def get_primary_tag(path: str) -> str | None:
    """Return the first Finder color tag name for *path*, or ``None`` if untagged.

    Convenience wrapper around :func:`get_color_tags` for callers that only
    need the primary (first) tag — e.g. for column display or sort keys.

    Args:
        path: Absolute filesystem path to the file or directory.

    Returns:
        First tag name string (e.g. ``"Red"``), or ``None`` if no tags.
    """
    tags = get_color_tags(path)
    return tags[0] if tags else None
