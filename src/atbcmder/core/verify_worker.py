"""
Post-copy verification worker.

Runs after a CopyMoveWorker completes (when CopyOptions.verify is True) to
compare source and destination files via checksum. Reuses the hashlib chunked
pattern from ChecksumWorker (ui/checksum_dlg.py) but operates on source/dest
pairs rather than standalone file lists.

Supported algorithms: sha256 (default), md5, sha1, crc32.
"""
from __future__ import annotations

import hashlib
import os
import stat
import zlib
from collections.abc import Callable
from typing import Any, Optional

from PySide6.QtCore import QObject, QThread, Signal


# Map algorithm name -> hasher factory. crc32 is handled specially (no hashlib).
_ALGO_FACTORIES: dict[str, Callable[[], Any]] = {
    "sha256": hashlib.sha256,
    "md5": hashlib.md5,
    "sha1": hashlib.sha1,
    "sha512": hashlib.sha512,
}

_CRC32 = "crc32"
ALLOWED_VERIFY_ALGORITHMS: frozenset[str] = frozenset({*_ALGO_FACTORIES, _CRC32})
_CHUNK_SIZE = 65536  # 64 KB — matches ChecksumWorker


def normalize_verify_algorithm(algorithm: str) -> str:
    """Validate and normalize *algorithm* against :data:`ALLOWED_VERIFY_ALGORITHMS`."""
    if not isinstance(algorithm, str):
        raise ValueError(f"Unsupported verification algorithm: {algorithm!r}")
    algo = algorithm.strip().lower()
    if algo not in ALLOWED_VERIFY_ALGORITHMS:
        raise ValueError(f"Unsupported verification algorithm: {algorithm}")
    return algo


def hash_file(
    path: str,
    algorithm: str = "sha256",
    is_cancelled: Callable[[], bool] | None = None,
    chunk_size: int = _CHUNK_SIZE,
) -> Optional[str]:
    """Return hex digest (or 8-char crc32 hex) of regular *path*, or None on error/cancel."""
    algo = normalize_verify_algorithm(algorithm)
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode):
            return None
        if algo == _CRC32:
            crc = 0
            with open(path, "rb") as f:
                while True:
                    if is_cancelled is not None and is_cancelled():
                        return None
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    crc = zlib.crc32(chunk, crc)
            return f"{crc & 0xFFFFFFFF:08x}"
        h = _ALGO_FACTORIES[algo]()
        with open(path, "rb") as f:
            while True:
                if is_cancelled is not None and is_cancelled():
                    return None
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def verify_file_pair(
    src: str,
    dest: str,
    algorithm: str = "sha256",
    is_cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Verify that regular files *src* and *dest* have matching checksums."""
    algo = normalize_verify_algorithm(algorithm)
    if is_cancelled is not None and is_cancelled():
        return False
    try:
        if not stat.S_ISREG(os.stat(src).st_mode):
            return False
        dest_lstat = os.lstat(dest)
        if stat.S_ISLNK(dest_lstat.st_mode) or not stat.S_ISREG(dest_lstat.st_mode):
            return False
    except OSError:
        return False

    src_hash = hash_file(src, algo, is_cancelled=is_cancelled)
    if is_cancelled is not None and is_cancelled():
        return False
    dest_hash = hash_file(dest, algo, is_cancelled=is_cancelled)
    if is_cancelled is not None and is_cancelled():
        return False
    return src_hash is not None and dest_hash is not None and src_hash == dest_hash


class VerifyWorker(QThread):
    """Background worker that verifies source/dest file pairs by checksum."""

    # (current_pair_label, index, total)
    progress = Signal(str, object, object)
    # (success: bool, message: str) — message lists any mismatches
    finished_verify = Signal(bool, str)

    def __init__(
        self,
        pairs: list[tuple[str, str]],
        algorithm: str = "sha256",
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._pairs = pairs  # list of (src_path, dest_path)
        self._algorithm = algorithm.strip().lower() if isinstance(algorithm, str) else ""
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _hash_file(self, path: str) -> Optional[str]:
        """Return hex digest (or crc32 int-as-hex) of file, or None on error/cancel."""
        try:
            return hash_file(path, self._algorithm, is_cancelled=lambda: self._cancelled)
        except ValueError:
            return None

    def run(self) -> None:
        if self._algorithm not in ALLOWED_VERIFY_ALGORITHMS:
            self.finished_verify.emit(False, f"Unsupported verification algorithm: {self._algorithm}")
            return
        total = len(self._pairs)
        mismatches: list[str] = []
        errors: list[str] = []

        for i, (src, dest) in enumerate(self._pairs):
            if self._cancelled:
                self.finished_verify.emit(False, "Cancelled")
                return

            label = os.path.basename(src)
            self.progress.emit(label, i, total)

            # Skip directories and symlinks — only verify regular files.
            if os.path.isdir(src) or os.path.islink(src):
                continue
            if not os.path.exists(dest) or os.path.islink(dest):
                errors.append(f"{label}: destination does not exist or is symlink")
                continue

            src_hash = self._hash_file(src)
            if self._cancelled:
                self.finished_verify.emit(False, "Cancelled")
                return
            dest_hash = self._hash_file(dest)
            if self._cancelled:
                self.finished_verify.emit(False, "Cancelled")
                return

            if src_hash is None:
                errors.append(f"{label}: could not read source")
            elif dest_hash is None:
                errors.append(f"{label}: could not read destination")
            elif src_hash != dest_hash:
                mismatches.append(label)

        if mismatches:
            msg = "Verify failed: " + ", ".join(mismatches[:20])
            if len(mismatches) > 20:
                msg += f" ... and {len(mismatches) - 20} more"
            self.finished_verify.emit(False, msg)
        elif errors:
            self.finished_verify.emit(False, "; ".join(errors[:20]))
        else:
            self.finished_verify.emit(True, f"Verified {total} file pair(s)")
