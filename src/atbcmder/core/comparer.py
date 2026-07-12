"""
File content comparison engine — compare files by content (byte-level or hash)
in bulk, with progress reporting.

Extends the ``DirectoryDiffer`` from ``differ.py`` with a bulk comparison
worker and fast/full/hash comparison modes.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from atbcmder.core.differ import BinaryDiffer, DirectoryDiffer, DirectoryDiffEntry, FileStatus


class CompareMode(Enum):
    """Comparison modes for content comparison."""
    FAST = "fast"     # first 4KB + last 4KB + size
    FULL = "full"     # full byte-level comparison
    HASH = "hash"     # SHA256 hash comparison


@dataclass
class ContentCompareResult:
    """Result of comparing a single file pair."""
    name: str
    identical: bool
    mode: CompareMode
    left_path: str = ""
    right_path: str = ""
    left_size: int = -1
    right_size: int = -1
    error: str = ""


class BulkComparer:
    """Compare many file pairs by content using a thread pool."""

    def __init__(self, mode: CompareMode = CompareMode.FAST, max_workers: int = 4,
                 skip_size_mb: int = 0) -> None:
        self._mode = mode
        self._max_workers = max_workers
        self._skip_size = skip_size_mb * 1024 * 1024
        self._cancelled = False
        self._binary_differ = BinaryDiffer()

    def cancel(self) -> None:
        self._cancelled = True

    def compare_pairs(
        self,
        pairs: list[tuple[str, str, str]],  # (name, left_path, right_path)
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> list[ContentCompareResult]:
        """Compare file pairs in bulk using a thread pool.

        Returns a list of results.
        """
        results: list[ContentCompareResult] = []
        total = len(pairs)

        with concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers) as executor:
            futures = {}
            for i, (name, left, right) in enumerate(pairs):
                if self._cancelled:
                    break

                # Check skip threshold
                try:
                    left_size = os.path.getsize(left)
                except OSError:
                    left_size = 0
                if self._skip_size > 0 and left_size > self._skip_size:
                    results.append(ContentCompareResult(
                        name=name, identical=False, mode=self._mode,
                        left_path=left, right_path=right, left_size=left_size,
                        error="skipped (too large)",
                    ))
                    continue

                future = executor.submit(self._compare_pair, name, left, right)
                futures[future] = (name, i)

                if progress_callback:
                    progress_callback(i, total, name)

            for future in concurrent.futures.as_completed(futures):
                if self._cancelled:
                    break
                try:
                    result = future.result()
                    results.append(result)
                except Exception as exc:
                    name, _ = futures[future]
                    results.append(ContentCompareResult(
                        name=name, identical=False, mode=self._mode, error=str(exc),
                    ))

        if progress_callback:
            progress_callback(len(results), total, "")

        return results

    def _compare_pair(self, name: str, left: str, right: str) -> ContentCompareResult:
        """Compare a single file pair."""
        try:
            left_size = os.path.getsize(left)
            right_size = os.path.getsize(right)
        except OSError as e:
            return ContentCompareResult(name=name, identical=False, mode=self._mode,
                                        error=f"File not accessible: {e}")

        # Size check
        if left_size != right_size:
            return ContentCompareResult(
                name=name, identical=False, mode=self._mode,
                left_path=left, right_path=right, left_size=left_size, right_size=right_size,
            )

        if self._mode == CompareMode.FAST:
            identical = self._compare_fast(left, right)
        elif self._mode == CompareMode.FULL:
            result = self._binary_differ.compare(left, right)
            identical = result.identical
        elif self._mode == CompareMode.HASH:
            identical = self._compare_hash(left, right)
        else:
            identical = False

        return ContentCompareResult(
            name=name, identical=identical, mode=self._mode,
            left_path=left, right_path=right, left_size=left_size, right_size=right_size,
        )

    @staticmethod
    def _compare_fast(left: str, right: str) -> bool:
        """Fast comparison: first 4KB, last 4KB, and size."""
        chunk_size = 4096

        try:
            with open(left, "rb") as lf, open(right, "rb") as rf:
                # First 4KB
                head1 = lf.read(chunk_size)
                head2 = rf.read(chunk_size)
                if head1 != head2:
                    return False

                # Last 4KB
                file_size = os.path.getsize(left)
                if file_size > chunk_size:
                    lf.seek(-min(chunk_size, file_size), os.SEEK_END)
                    rf.seek(-min(chunk_size, file_size), os.SEEK_END)
                    tail1 = lf.read()
                    tail2 = rf.read()
                    if tail1 != tail2:
                        return False

            return True
        except Exception:
            return False

    @staticmethod
    def _compare_hash(left: str, right: str) -> bool:
        """Compare SHA256 hashes."""
        def file_hash(path: str) -> str:
            h = hashlib.sha256()
            try:
                with open(path, "rb") as f:
                    while True:
                        chunk = f.read(65536)
                        if not chunk:
                            break
                        h.update(chunk)
                return h.hexdigest()
            except Exception:
                return ""

        return file_hash(left) == file_hash(right)