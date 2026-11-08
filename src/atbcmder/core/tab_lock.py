"""Folder tab lock states (Total/Double Commander tab locking, issue #180)."""
from __future__ import annotations

import os

LOCK_NORMAL = "normal"
LOCK_DIRS_IN_NEW_TAB = "locked"            # DC tlsDirsInNewTab: "Lock this tab"
LOCK_PATH_RESETS = "locked_with_subdirs"   # DC tlsPathResets: "Locked, but directory changes allowed"
LOCK_NO_NAVIGATION = "locked_no_nav"       # DC tlsPathLocked: directory changes refused

LOCK_MODES = (LOCK_NORMAL, LOCK_DIRS_IN_NEW_TAB, LOCK_PATH_RESETS, LOCK_NO_NAVIGATION)


def same_path(a: str, b: str) -> bool:
    """Compare two panel paths (local or ``vfs://``) ignoring trailing separators."""
    if not a or not b:
        return False
    if a.startswith("vfs://") or b.startswith("vfs://"):
        return a.rstrip("/") == b.rstrip("/")
    return os.path.normpath(a) == os.path.normpath(b)
