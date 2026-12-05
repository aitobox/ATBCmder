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


_fallback_dir: Path | None = None


def vfs_temp_root() -> Path:
    """Return this user's parent directory of all per-process VFS temp dirs.

    The name carries the uid on POSIX so users sharing ``/tmp`` never share
    (or can pre-create) each other's root.
    """
    name = f"{_ROOT_NAME}-{os.getuid()}" if hasattr(os, "getuid") else _ROOT_NAME
    return Path(tempfile.gettempdir()) / name


def _is_private_dir(path: Path) -> bool:
    """True if *path* is a real directory (not a symlink) owned by us."""
    try:
        st = path.lstat()
    except OSError:
        return False
    if path.is_symlink() or not path.is_dir():
        return False
    return not hasattr(os, "getuid") or st.st_uid == os.getuid()


def vfs_temp_dir() -> Path:
    """Return (creating it if needed) this process's VFS temp directory.

    If the expected location is not a private directory (e.g. another user
    planted it on a shared ``/tmp``), a fresh ``mkdtemp`` directory is used
    instead; it is simply not purged on the next start.
    """
    global _fallback_dir
    root = vfs_temp_root()
    path = root / str(os.getpid())
    try:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.mkdir(exist_ok=True, mode=0o700)
        if _is_private_dir(root) and _is_private_dir(path):
            return path
        logger.warning("VFS temp dir %s is not private; using a fresh one", path)
    except OSError as exc:
        logger.warning("Cannot create VFS temp dir %s: %s", path, exc)
    if _fallback_dir is None or not _fallback_dir.is_dir():
        _fallback_dir = Path(tempfile.mkdtemp(prefix=f"{_ROOT_NAME}-"))
    return _fallback_dir


def purge_stale_vfs_temp_dirs() -> int:
    """Delete VFS temp dirs left by processes that are no longer running.

    Directories of live processes (including this one and other running
    ATBCmder instances) are never touched.  Entries that are not
    pid-named directories are ignored.  Returns the number of directories
    removed; failures are logged, never raised.
    """
    root = vfs_temp_root()
    if not root.exists():
        return 0
    if not _is_private_dir(root):
        logger.warning("Not purging VFS temp root %s: not a private directory", root)
        return 0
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
        if not child.name.isdecimal() or child.is_symlink() or not child.is_dir():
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


ARCHIVE_TEMP_PREFIX = "arc-"


def make_archive_temp_dir() -> str:
    """Create a private folder under :func:`vfs_temp_dir` for one extracted archive member."""
    return tempfile.mkdtemp(prefix=ARCHIVE_TEMP_PREFIX, dir=vfs_temp_dir())


def discard_vfs_temp(tmp_path: str) -> None:
    """Delete a VFS temp copy; an extracted archive member takes its private folder with it."""
    try:
        rel = os.path.relpath(tmp_path, vfs_temp_dir())
    except ValueError:
        rel = ".."
    top = rel.split(os.sep, 1)[0]
    if not rel.startswith("..") and top.startswith(ARCHIVE_TEMP_PREFIX) and top != rel:
        shutil.rmtree(vfs_temp_dir() / top, ignore_errors=True)
        return
    try:
        os.unlink(tmp_path)
    except FileNotFoundError:
        pass
    except OSError as exc:  # best-effort cleanup; the file is purged on next start
        logger.debug("Could not delete VFS temp %s: %s", tmp_path, exc)
