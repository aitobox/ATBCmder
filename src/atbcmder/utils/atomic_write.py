"""Crash-safe file replacement: write to a temp file, fsync, then ``os.replace``.

A reader (or a crash) sees either the complete old file or the complete new
file, never a truncated one. Symlinked targets are written through to the real
file so the link survives, and the original permission bits are preserved.
"""

from __future__ import annotations

import errno
import os
import tempfile


def _resolve_target(path: str | os.PathLike[str]) -> str:
    target = os.fspath(path)
    return os.path.realpath(target) if os.path.islink(target) else target


def _initial_default_file_mode() -> int:
    """Capture default new-file permission bits from process umask once at import."""
    umask = os.umask(0o022)
    os.umask(umask)
    return 0o666 & ~umask


_DEFAULT_FILE_MODE: int = _initial_default_file_mode()


def _target_mode(target: str) -> int:
    try:
        return os.stat(target).st_mode & 0o7777
    except OSError:
        return _DEFAULT_FILE_MODE


def atomic_write_bytes(path: str | os.PathLike[str], data: bytes) -> None:
    """Atomically replace *path* with *data*.

    Raises ``OSError`` on failure (``PermissionError`` for a read-only target);
    the original file is left untouched and the temporary file is removed.
    """
    target = _resolve_target(path)
    directory = os.path.dirname(target) or "."
    # os.replace only needs a writable directory; keep honouring a read-only
    # file the way a plain open(path, "w") would.
    if os.path.exists(target) and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), target)
    mode = _target_mode(target)

    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tmp_atb_save_")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(tmp_path, mode)
        except OSError:
            pass
        os.replace(tmp_path, target)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def atomic_write_text(
    path: str | os.PathLike[str],
    text: str,
    encoding: str = "utf-8",
) -> None:
    """Encode *text* first, then atomically replace *path*.

    Encoding happens before any disk access, so ``UnicodeEncodeError`` /
    ``LookupError`` never damage the existing file. No newline translation is
    performed; callers pass text with the line endings they want.
    """
    atomic_write_bytes(path, text.encode(encoding))
