"""Per-process scratch directory for local copies of VFS (remote/archive) files.

Files downloaded so that an external application can open them cannot be
deleted when the launch returns: launchers such as ``open -a`` exit at once
while the real app keeps the file open.  They are therefore kept in a
directory owned by this process (``<tmp>/atbcmder-vfs/<pid>``) and purged on
the next start, once the owning process is gone.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path

import psutil

logger = logging.getLogger(__name__)

_ROOT_NAME = "atbcmder-vfs"


def vfs_temp_root() -> Path:
    """Return the shared parent directory of all per-process VFS temp dirs."""
    return Path(tempfile.gettempdir()) / _ROOT_NAME


def vfs_temp_dir() -> Path:
    """Return (creating it if needed) this process's VFS temp directory."""
    path = vfs_temp_root() / str(os.getpid())
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def purge_stale_vfs_temp_dirs() -> int:
    """Delete VFS temp dirs left by processes that are no longer running.

    Directories of live processes (including this one and other running
    ATBCmder instances) are never touched.  Entries that are not
    pid-named directories are ignored.  Returns the number of directories
    removed; failures are logged, never raised.
    """
    root = vfs_temp_root()
    try:
        children = list(root.iterdir())
    except FileNotFoundError:
        return 0
    except OSError as exc:
        logger.warning("Cannot scan VFS temp root %s: %s", root, exc)
        return 0

    removed = 0
    own_pid = os.getpid()
    for child in children:
        if not child.name.isdigit() or child.is_symlink() or not child.is_dir():
            continue
        pid = int(child.name)
        if pid == own_pid or psutil.pid_exists(pid):
            continue
        try:
            shutil.rmtree(child)
            removed += 1
        except OSError as exc:
            logger.warning("Cannot remove stale VFS temp dir %s: %s", child, exc)
    return removed
