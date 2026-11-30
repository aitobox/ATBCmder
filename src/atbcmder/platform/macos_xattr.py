"""
macOS extended attributes (xattr) handling.

Provides cross-platform-safe wrappers around the `xattr` PyPI library for
preserving Finder tags, comments, quarantine, com.apple.metadata:* and other
extended attributes during copy operations. On non-macOS platforms or when the
`xattr` library is not installed, all calls are silent no-ops.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys

logger = logging.getLogger(__name__)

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

# Darwin statfs definitions for detecting network / remote mounts
_MNT_LOCAL = 0x00001000  # filesystem is stored locally

_NETWORK_FS_TYPES: set[bytes] = {
    b"smbfs",
    b"nfs",
    b"afpfs",
    b"webdav",
    b"cifs",
    b"ftp",
    b"sshfs",
}

_LOCAL_FS_TYPES: set[bytes] = {
    b"apfs",
    b"hfs",
    b"msdos",
    b"exfat",
    b"ntfs",
    b"autofs",
}

# Dangerous extended attributes that cause kernel/driver crashes, memory corruption,
# or create unwanted AppleDouble (._) files on network shares or non-native targets.
# On macOS 12 (Monterey) x86_64, writing com.apple.ResourceFork or com.apple.FinderInfo
# to an SMB mount triggers an uncatchable SIGSEGV/EXC_BAD_ACCESS in smbfs.kext.
DANGEROUS_XATTRS: set[str | bytes] = {
    "com.apple.ResourceFork",
    "com.apple.FinderInfo",
    "com.apple.provenance",
    "com.apple.lastuseddate#PS",
    b"com.apple.ResourceFork",
    b"com.apple.FinderInfo",
    b"com.apple.provenance",
    b"com.apple.lastuseddate#PS",
}

# Maximum attribute size to copy (128 KB). Extended attributes are meant for small
# metadata; oversized attributes can cause buffer overflows or target FS failures.
MAX_XATTR_SIZE_BYTES: int = 131072


if sys.platform == "darwin":
    class _DarwinStatFS(ctypes.Structure):
        _fields_ = [
            ("f_bsize", ctypes.c_uint32),
            ("f_iosize", ctypes.c_int32),
            ("f_blocks", ctypes.c_uint64),
            ("f_bfree", ctypes.c_uint64),
            ("f_bavail", ctypes.c_uint64),
            ("f_files", ctypes.c_uint64),
            ("f_ffree", ctypes.c_uint64),
            ("f_fsid", ctypes.c_int32 * 2),
            ("f_owner", ctypes.c_uint32),
            ("f_type", ctypes.c_uint32),
            ("f_flags", ctypes.c_uint32),
            ("f_fssubtype", ctypes.c_uint32),
            ("f_fstypename", ctypes.c_char * 16),
            ("f_mntonname", ctypes.c_char * 1024),
            ("f_mntfromname", ctypes.c_char * 1024),
            ("f_reserved", ctypes.c_uint32 * 8),
        ]

    try:
        _libc = ctypes.CDLL(None)
        # On macOS x86_64, the 64-bit inode statfs is 'statfs64' or 'statfs$INODE64'.
        # Legacy 'statfs' on x86_64 uses a 32-bit legacy struct with different field offsets.
        # On ARM64, 'statfs' and 'statfs64' both point to the 64-bit implementation.
        _statfs = (
            getattr(_libc, "statfs64", None)
            or getattr(_libc, "statfs$INODE64", None)
            or getattr(_libc, "statfs", None)
        )
        if _statfs is not None:
            _statfs.argtypes = [ctypes.c_char_p, ctypes.POINTER(_DarwinStatFS)]
            _statfs.restype = ctypes.c_int
    except Exception:
        _statfs = None  # type: ignore[assignment]
else:
    _statfs = None  # type: ignore[assignment]


def is_network_filesystem(path: str) -> bool:
    """Return True if path is on a remote or network-mounted filesystem.

    Checks:
    1. VFS or remote URI schemes (vfs://, smb://, nfs://, etc.)
    2. Windows UNC paths (\\\\server\\share)
    3. macOS Darwin statfs(2): checks MNT_LOCAL flag and filesystem type name.
    """
    if not path or not isinstance(path, str):
        return False

    lower_path = path.lower()

    # Fast check for URI schemes or VFS
    if path.startswith("vfs://"):
        return True
    if lower_path.startswith((
        "smb://", "cifs://", "nfs://", "afp://", "webdav://", "dav://", "ftp://", "sftp://"
    )):
        return True

    # Windows UNC network paths
    if lower_path.startswith(("\\\\", "//")):
        if sys.platform == "win32" or lower_path.startswith("\\\\"):
            return True

    if sys.platform == "darwin" and _statfs is not None:
        try:
            check_path = os.path.abspath(path)
            while check_path and not os.path.exists(check_path):
                parent = os.path.dirname(check_path)
                if parent == check_path:
                    break
                check_path = parent

            if check_path and os.path.exists(check_path):
                st = _DarwinStatFS()
                ret = _statfs(check_path.encode("utf-8", "surrogateescape"), ctypes.byref(st))
                if ret == 0:
                    fstype = st.f_fstypename.rstrip(b"\x00").lower()
                    if fstype in _NETWORK_FS_TYPES:
                        return True
                    if fstype in _LOCAL_FS_TYPES:
                        return False
                    # If MNT_LOCAL is not set, this filesystem is remote/network
                    if not (st.f_flags & _MNT_LOCAL):
                        return True
                    return False
        except Exception as exc:
            logger.debug("statfs network filesystem check failed for %s: %s", path, exc)

    # Generic fallback: check known mount indicators
    if "/volumes/" in lower_path:
        if any(keyword in lower_path for keyword in ("smb", "nfs", "cifs", "webdav", "nas")):
            return True

    return False


def mount_info(path: str) -> tuple[str, str, str] | None:
    """Return ``(fstype, mounted_on, mounted_from)`` of the volume holding *path* (macOS only)."""
    if sys.platform != "darwin" or _statfs is None or not path or path.startswith("vfs://"):
        return None
    st = _DarwinStatFS()
    try:
        ret = _statfs(os.path.abspath(path).encode("utf-8", "surrogateescape"), ctypes.byref(st))
    except (OSError, ValueError) as exc:
        logger.debug("statfs failed for %s: %s", path, exc)
        return None
    if ret != 0:
        return None

    def _text(raw: bytes) -> str:
        return raw.rstrip(b"\x00").decode("utf-8", "surrogateescape")

    return _text(st.f_fstypename).lower(), _text(st.f_mntonname), _text(st.f_mntfromname)


def has_xattr_support() -> bool:
    """Return True if xattr operations are available on this platform."""
    return _HAS_XATTR


def copy_xattrs(src: str, dest: str) -> None:
    """Copy extended attributes from src to dest.

    Silently skips attributes that cannot be set on the target filesystem
    (e.g. copying to FAT32/exFAT which lack xattr support, or network shares
    like SMB/NFS where setxattr can crash the smbfs driver or pollute shares
    with AppleDouble ._ files). No-ops on non-macOS platforms or when the
    xattr library is unavailable.
    """
    if not _HAS_XATTR or _xattr is None:
        return

    # Never attempt to write extended attributes to network shares.
    if is_network_filesystem(dest):
        return

    try:
        names = _xattr.listxattr(src, symlink=True)
    except OSError:
        return

    for name in names:
        if name in DANGEROUS_XATTRS:
            continue
        try:
            value = _xattr.getxattr(src, name, symlink=True)
            if len(value) > MAX_XATTR_SIZE_BYTES:
                continue
            is_symlink = os.path.islink(dest)
            _xattr.setxattr(dest, name, value, 0, symlink=is_symlink)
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
                _xattr.removexattr(path, name, symlink=True)
            except OSError:
                continue
    except OSError:
        return
