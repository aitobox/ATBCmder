"""
macOS extended attributes (xattr) handling.

Provides cross-platform-safe wrappers around the `xattr` PyPI library for
preserving Finder tags, comments, quarantine, com.apple.metadata:* and other
extended attributes during copy operations. On non-macOS platforms or when the
`xattr` library is not installed, all calls are silent no-ops.
"""
from __future__ import annotations

import os
import sys

try:
    if sys.platform == "darwin":
        import xattr as _xattr  # type: ignore[import-not-found]
        _HAS_XATTR = True
    else:
        _xattr = None  # type: ignore[assignment]
        _HAS_XATTR = False
except ImportError:
    _xattr = None  # type: ignore[assignment]
    _HAS_XATTR = False


def has_xattr_support() -> bool:
    """Return True if xattr operations are available on this platform."""
    return _HAS_XATTR


def copy_xattrs(src: str, dest: str) -> None:
    """Copy extended attributes from src to dest.

    Silently skips attributes that cannot be set on the target filesystem
    (e.g. copying to FAT32/exFAT which lack xattr support). No-ops on
    non-macOS platforms or when the xattr library is unavailable.
    """
    if not _HAS_XATTR or _xattr is None:
        return
    try:
        names = _xattr.listxattr(src, symlink=True)
    except OSError:
        return
    for name in names:
        try:
            value = _xattr.getxattr(src, name, symlink=True)
            _xattr.setxattr(dest, name, value, 0)
        except OSError:
            # Target filesystem may not support this attribute — skip silently.
            # Matches the "When cannot set property: Ask/Skip" flow's auto-skip path.
            continue


def clear_xattrs(path: str) -> None:
    """Remove all extended attributes from a path (used for clean targets)."""
    if not _HAS_XATTR or _xattr is None:
        return
    try:
        names = _xattr.listxattr(path, symlink=True)
        for name in names:
            try:
                _xattr.removexattr(path, name)
            except OSError:
                continue
    except OSError:
        return
