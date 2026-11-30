"""
Shared types and helpers for the Directory Synchronizer (cm_SyncDirs).
Operation constants, SyncDiffItem and path snapshots used by the workers and the dialog.
"""
from __future__ import annotations

import os
import stat
from typing import Callable, NamedTuple

# Time tolerance for file modification time comparison (seconds).
# Accounts for FAT/NTFS timestamp rounding differences.
_MTIME_TOLERANCE_SECS = 2.0

# Operation direction constants
OP_EQUAL = "="           # Files are identical
OP_COPY_RIGHT = "->"     # Copy left to right
OP_COPY_LEFT = "<-"      # Copy right to left
OP_DELETE_RIGHT = "X-"   # Delete on right (asymmetric mirror mode)
OP_DELETE_LEFT = "-X"    # Delete on left
OP_DELETE_BOTH = "X-X"   # Delete on both left and right
OP_CONFLICT = "!="       # Dir/file conflict or differing with date ignored
OP_DO_NOTHING = "--"     # Skip / user chose to do nothing


class SyncDiffItem(NamedTuple):
    """One comparison result row representing differences between left and right."""
    rel_path: str
    operation: str           # One of OP_* constants
    description: str
    left_path: str           # Always absolute path under left directory
    right_path: str          # Always absolute path under right directory
    left_size: int = -1      # -1 if file does not exist on left
    left_mtime: float = 0.0
    right_size: int = -1     # -1 if file does not exist on right
    right_mtime: float = 0.0
    is_directory: bool = False
    left_is_dir: bool = False
    right_is_dir: bool = False
    original_operation: str = ""
    # Snapshots distinguish a deliberately missing side (None) from results
    # constructed by older callers that have no comparison snapshot.
    left_snapshot: tuple[tuple[object, ...], ...] | None = None
    right_snapshot: tuple[tuple[object, ...], ...] | None = None
    snapshot_captured: bool = False
    user_overridden: bool = False
    left_root_identity: tuple[object, ...] | None = None
    right_root_identity: tuple[object, ...] | None = None


def _stat_fingerprint(path: str) -> tuple[object, ...] | None:
    """Return a no-follow identity/metadata fingerprint for one directory entry."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    return ("", *_stat_metadata(st))


def _stat_metadata(st: os.stat_result) -> tuple[object, ...]:
    """Return the metadata fields shared by comparison snapshots and dirfd checks."""
    return (
        st.st_dev,
        st.st_ino,
        stat.S_IFMT(st.st_mode),
        st.st_mode,
        st.st_size,
        st.st_mtime_ns,
        st.st_ctime_ns,
    )


def _directory_identity(path: str) -> tuple[object, ...]:
    """Capture a root directory's canonical location and stable inode identity."""
    st = os.stat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise NotADirectoryError(path)
    return (os.path.realpath(path), st.st_dev, st.st_ino, stat.S_IFMT(st.st_mode))


class _SnapshotCancelledError(RuntimeError):
    """Raised when a cancellable subtree snapshot is interrupted."""


def _path_snapshot(
    path: str, cancel_check: Callable[[], bool] | None = None
) -> tuple[tuple[object, ...], ...] | None:
    """Capture a no-follow metadata snapshot for a path and any affected subtree."""
    if cancel_check and cancel_check():
        raise _SnapshotCancelledError(path)
    if not os.path.lexists(path):
        return None

    root = os.path.abspath(path)
    pending = [(root, "")]
    entries: list[tuple[object, ...]] = []
    while pending:
        if cancel_check and cancel_check():
            raise _SnapshotCancelledError(path)
        current, relative = pending.pop()
        st = os.lstat(current)
        entries.append((
            relative,
            st.st_dev,
            st.st_ino,
            stat.S_IFMT(st.st_mode),
            st.st_mode,
            st.st_size,
            st.st_mtime_ns,
            st.st_ctime_ns,
        ))
        if stat.S_ISDIR(st.st_mode):
            with os.scandir(current) as iterator:
                names = sorted(entry.name for entry in iterator)
            pending.extend(
                (os.path.join(current, name), os.path.join(relative, name) if relative else name)
                for name in reversed(names)
            )
    return tuple(entries)


def _directories_overlap(left: str, right: str) -> bool:
    """Return True when either directory is the same as or inside the other."""
    left_real = os.path.realpath(left)
    right_real = os.path.realpath(right)
    try:
        if os.path.samefile(left_real, right_real):
            return True
    except OSError:  # identity check is unanswerable; fall through to the normal path
        pass

    # samefile on each ancestor also handles case-insensitive volumes and
    # symlink aliases without relying on platform-specific path casing rules.
    for descendant, ancestor in ((left_real, right_real), (right_real, left_real)):
        current = descendant
        while True:
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
            try:
                if os.path.samefile(current, ancestor):
                    return True
            except OSError:
                if os.path.normcase(current) == os.path.normcase(ancestor):
                    return True
    return False


def _path_parent_within_root(path: str, root: str) -> bool:
    """Check that resolving a target's parent keeps it inside the sync root."""
    parent = os.path.realpath(os.path.dirname(path) or ".")
    canonical_root = os.path.realpath(root)
    try:
        common = os.path.commonpath((parent, canonical_root))
    except ValueError:
        return False
    return os.path.normcase(common) == os.path.normcase(canonical_root)


class _StaleSyncActionError(RuntimeError):
    """Raised when a path no longer matches the state reviewed by the user."""
