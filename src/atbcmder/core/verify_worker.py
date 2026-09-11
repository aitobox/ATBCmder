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
import zlib
from typing import Optional

from PySide6.QtCore import QObject, QThread, Signal


# Map algorithm name -> hasher factory. crc32 is handled specially (no hashlib).
_ALGO_FACTORIES = {
    "sha256": lambda: hashlib.sha256(),
    "md5": lambda: hashlib.md5(),
    "sha1": lambda: hashlib.sha1(),
    "sha512": lambda: hashlib.sha512(),
}

_CRC32 = "crc32"
_CHUNK_SIZE = 65536  # 64 KB — matches ChecksumWorker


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
        self._algorithm = algorithm.lower()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _hash_file(self, path: str) -> Optional[str]:
        """Return hex digest (or crc32 int-as-hex) of file, or None on error/cancel."""
        try:
            if self._algorithm == _CRC32:
                crc = 0
                with open(path, "rb") as f:
                    while True:
                        if self._cancelled:
                            return None
                        chunk = f.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        crc = zlib.crc32(chunk, crc)
                return f"{crc & 0xFFFFFFFF:08x}"
            else:
                factory = _ALGO_FACTORIES.get(self._algorithm)
                if factory is None:
                    return None
                h = factory()
                with open(path, "rb") as f:
                    while True:
                        if self._cancelled:
                            return None
                        chunk = f.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        h.update(chunk)
                return h.hexdigest()
        except OSError:
            return None

    def run(self) -> None:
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
