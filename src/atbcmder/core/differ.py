"""
Core diff engine — text, binary, and directory comparison.

Text:   uses ``difflib`` (stdlib) to produce structured diff hunks.
Binary: chunked byte-level comparison with fast size/hash pre-checks.
Directory: recursive comparison using ``filecmp`` with filtering.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Generator, Optional

import difflib
import filecmp
import hashlib
import logging
import os

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Diff types
# ---------------------------------------------------------------------------

class DiffType(Enum):
    ADDED = "added"
    REMOVED = "removed"
    CHANGED = "changed"
    SAME = "same"
    SKIPPED = "skipped"


class FileStatus(Enum):
    SAME = "same"
    DIFFERENT = "different"
    LEFT_ONLY = "left_only"
    RIGHT_ONLY = "right_only"
    SKIPPED = "skipped"


# ---------------------------------------------------------------------------
# Text diff
# ---------------------------------------------------------------------------

@dataclass
class DiffHunk:
    """A single difference hunk between two texts."""
    diff_type: DiffType
    left_start: int       # 1-indexed line in left file
    left_end: int
    right_start: int      # 1-indexed line in right file
    right_end: int
    left_lines: list[str] = field(default_factory=list)
    right_lines: list[str] = field(default_factory=list)


@dataclass
class TextDiffResult:
    """Result of comparing two text files."""
    hunks: list[DiffHunk]
    left_path: str
    right_path: str
    identical: bool
    total_left_lines: int
    total_right_lines: int


def detect_file_attributes(path: str) -> tuple[bool, str, str]:
    """Detect if file is binary, its encoding, and its predominant line ending ('\r\n' or '\n').

    Returns (is_binary, encoding, newline).
    """
    if not os.path.exists(path) or os.path.isdir(path):
        return False, "utf-8", "\n"

    try:
        with open(path, "rb") as f:
            sample = f.read(8192)
    except Exception as exc:
        logger.warning("Failed to inspect %s: %s", path, exc)
        return False, "utf-8", "\n"

    if not sample:
        return False, "utf-8", "\n"

    # Binary check: null bytes in sample indicate binary data
    is_binary = b"\x00" in sample

    # Line ending detection
    newline = "\r\n" if b"\r\n" in sample else "\n"

    # Encoding detection
    if sample.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    elif sample.startswith(b"\xff\xfe"):
        encoding = "utf-16-le"
    elif sample.startswith(b"\xfe\xff"):
        encoding = "utf-16-be"
    else:
        try:
            sample.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            try:
                sample.decode("gb18030")
                encoding = "gb18030"
            except UnicodeDecodeError:
                encoding = "latin-1"

    return is_binary, encoding, newline


class TextDiffer:
    """Text file comparison using ``difflib``."""

    MAX_DIFF_FILE_SIZE = 50 * 1024 * 1024  # 50 MB
    MAX_DIFF_LINES = 100000  # Safe cap to prevent SequenceMatcher O(N^2) GUI freezes

    @classmethod
    def read_file_safe(cls, path: str) -> tuple[list[str], str, str, bool, bool]:
        """Safely read lines from file with attributes.

        Returns (lines, encoding, newline, is_binary, is_truncated).
        """
        is_binary, encoding, newline = detect_file_attributes(path)
        if is_binary:
            return [], encoding, newline, True, False

        if not os.path.exists(path):
            return [], encoding, newline, False, False

        try:
            size = os.path.getsize(path)
            if size > cls.MAX_DIFF_FILE_SIZE:
                return (
                    [f"[File '{os.path.basename(path)}' exceeds maximum diff size limit]"],
                    encoding,
                    newline,
                    False,
                    True,
                )

            lines = []
            is_truncated = False
            with open(path, "r", encoding=encoding, errors="replace") as f:
                for idx, line in enumerate(f):
                    if idx >= cls.MAX_DIFF_LINES:
                        lines.append(f"[Truncated: Exceeded {cls.MAX_DIFF_LINES} lines limit]")
                        is_truncated = True
                        break
                    lines.append(line.rstrip("\r\n"))
            return lines, encoding, newline, False, is_truncated
        except Exception as exc:
            logger.warning("Failed to read lines from %s: %s", path, exc)
            return [], encoding, newline, False, False

    def __init__(self, ignore_whitespace: bool = False, ignore_case: bool = False,
                 ignore_blank: bool = False) -> None:
        self._ignore_ws = ignore_whitespace
        self._ignore_case = ignore_case
        self._ignore_blank = ignore_blank

    def diff_files(self, left_path: str, right_path: str, encoding: str = "utf-8") -> TextDiffResult:
        """Compare two text files and return structured diff."""
        left_lines = self._read_lines(left_path, encoding)
        right_lines = self._read_lines(right_path, encoding)

        return self.diff_lines(left_lines, right_lines, left_path, right_path)

    def diff_lines(self, left_lines: list[str], right_lines: list[str],
                   left_path: str = "", right_path: str = "") -> TextDiffResult:
        """Compare two pre-read line lists."""
        # Apply filters
        cmp_left = self._filter_lines(left_lines)
        cmp_right = self._filter_lines(right_lines)

        matcher = difflib.SequenceMatcher(a=cmp_left, b=cmp_right, autojunk=False)
        hunks: list[DiffHunk] = []

        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue

            if tag == "replace":
                dt = DiffType.CHANGED
            elif tag == "delete":
                dt = DiffType.REMOVED
            elif tag == "insert":
                dt = DiffType.ADDED
            else:
                dt = DiffType.SAME

            hunks.append(DiffHunk(
                diff_type=dt,
                left_start=i1 + 1,
                left_end=i2,
                right_start=j1 + 1,
                right_end=j2,
                left_lines=left_lines[i1:i2],
                right_lines=right_lines[j1:j2],
            ))

        return TextDiffResult(
            hunks=hunks,
            left_path=left_path,
            right_path=right_path,
            identical=len(hunks) == 0,
            total_left_lines=len(left_lines),
            total_right_lines=len(right_lines),
        )

    def _read_lines(self, path: str, encoding: str) -> list[str]:
        try:
            if not os.path.exists(path):
                return []
            if os.path.getsize(path) > self.MAX_DIFF_FILE_SIZE:
                return [f"[File '{os.path.basename(path)}' exceeds maximum diff size limit]"]
            lines = []
            with open(path, "r", encoding=encoding, errors="replace") as f:
                for idx, line in enumerate(f):
                    if idx >= self.MAX_DIFF_LINES:
                        lines.append(f"[Truncated: Exceeded {self.MAX_DIFF_LINES} lines limit]")
                        break
                    lines.append(line.rstrip("\r\n"))
            return lines
        except Exception as exc:
            logger.warning("Failed to read lines from %s: %s", path, exc)
            return []

    def _filter_lines(self, lines: list[str]) -> list[str]:
        """Apply ignore filters to produce comparison lines."""
        result = []
        for line in lines:
            l = line
            if self._ignore_ws:
                l = l.strip()
            if self._ignore_case:
                l = l.lower()
            if self._ignore_blank and l.strip() == "":
                continue
            result.append(l)
        return result

    def unified_diff(self, left_path: str, right_path: str, encoding: str = "utf-8",
                     context: int = 3) -> list[str]:
        """Return unified diff output as a list of lines."""
        left_lines = self._read_lines(left_path, encoding)
        right_lines = self._read_lines(right_path, encoding)
        cmp_left = self._filter_lines(left_lines)
        cmp_right = self._filter_lines(right_lines)

        return list(difflib.unified_diff(
            cmp_left, cmp_right,
            fromfile=left_path, tofile=right_path,
            n=context,
        ))


# ---------------------------------------------------------------------------
# Binary diff
# ---------------------------------------------------------------------------

@dataclass
class BinaryDiffResult:
    """Result of binary comparison."""
    left_path: str
    right_path: str
    identical: bool
    left_size: int
    right_size: int
    first_diff_offset: int = -1   # byte offset of first difference, -1 if identical


class BinaryDiffer:
    """Binary file comparison with chunked reading."""

    CHUNK_SIZE: int = 65536  # 64KB

    def compare(self, left_path: str, right_path: str) -> BinaryDiffResult:
        """Compare two binary files byte-by-byte.

        C3-2 fix: previously the equal-size-but-different path read each file
        *twice* (once for SHA256, once for _find_first_diff).  Now we do a
        single-pass chunk comparison that short-circuits on the first differing
        byte, which is O(k) where k = position of first diff rather than O(n).
        The hash path is kept only for the identical case where it avoids the
        full byte loop on a second pass.
        """
        left_size = os.path.getsize(left_path) if os.path.exists(left_path) else 0
        right_size = os.path.getsize(right_path) if os.path.exists(right_path) else 0

        # Fast path: different sizes → immediately different
        if left_size != right_size:
            return BinaryDiffResult(
                left_path=left_path, right_path=right_path,
                identical=False, left_size=left_size, right_size=right_size,
                first_diff_offset=min(left_size, right_size),
            )

        # Single-pass comparison: find first differing byte.
        # Returns (-1, True) if identical, or (offset, False) on first diff.
        first_diff = self._find_first_diff(left_path, right_path)
        return BinaryDiffResult(
            left_path=left_path, right_path=right_path,
            identical=(first_diff == -1), left_size=left_size, right_size=right_size,
            first_diff_offset=first_diff,
        )

    def _same_hash(self, left: str, right: str) -> bool:
        """Compare SHA256 hashes. Much faster than byte-by-byte for large identical files."""
        return self._file_hash(left) == self._file_hash(right)

    def _file_hash(self, path: str) -> str:
        h = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(self.CHUNK_SIZE)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.hexdigest()
        except FileNotFoundError:
            return ""

    def _find_first_diff(self, left: str, right: str) -> int:
        """Returns the byte offset of the first difference, or -1 if identical."""
        try:
            with open(left, "rb") as lf, open(right, "rb") as rf:
                offset = 0
                while True:
                    lc = lf.read(self.CHUNK_SIZE)
                    rc = rf.read(self.CHUNK_SIZE)
                    if not lc and not rc:
                        return -1
                    if len(lc) != len(rc):
                        return offset + min(len(lc), len(rc))
                    for i in range(len(lc)):
                        if lc[i] != rc[i]:
                            return offset + i
                    offset += len(lc)
        except FileNotFoundError:
            return 0
        return -1


# ---------------------------------------------------------------------------
# Directory diff
# ---------------------------------------------------------------------------

@dataclass
class DirectoryDiffEntry:
    """A single file comparison result in directory diff."""
    name: str
    status: FileStatus
    left_path: str = ""
    right_path: str = ""
    left_size: int = -1
    right_size: int = -1
    left_mtime: float = 0.0
    right_mtime: float = 0.0


@dataclass
class DirectoryDiffResult:
    """Result of comparing two directories."""
    left_dir: str
    right_dir: str
    entries: list[DirectoryDiffEntry]
    total_same: int = 0
    total_different: int = 0
    total_left_only: int = 0
    total_right_only: int = 0
    total_skipped: int = 0


class DirectoryDiffer:
    """Directory comparison using filecmp + size/date heuristics."""

    def __init__(self, skip_size_threshold: int = 0, extensions: Optional[list[str]] = None) -> None:
        """ *skip_size_threshold*: skip binary comparison for files > this size (0 = no skip).
            *extensions*: only compare files with these extensions (empty = all).
        """
        self._skip_size = skip_size_threshold
        self._extensions = {e.lower().lstrip(".") for e in extensions} if extensions else None

    def compare(self, left_dir: str, right_dir: str) -> DirectoryDiffResult:
        """Compare two directories recursively."""
        left_path = Path(left_dir)
        right_path = Path(right_dir)

        entries: list[DirectoryDiffEntry] = []
        stats = {"same": 0, "different": 0, "left_only": 0, "right_only": 0, "skipped": 0}

        # Collect all relative file paths from both sides
        left_files = self._collect_files(left_path)
        right_files = self._collect_files(right_path)
        all_names = sorted(left_files.keys() | right_files.keys())

        for name in all_names:
            left_full = str(left_path / name) if name in left_files else ""
            right_full = str(right_path / name) if name in right_files else ""

            if name in left_files and name not in right_files:
                entries.append(DirectoryDiffEntry(name=name, status=FileStatus.LEFT_ONLY,
                                                  left_path=left_full,
                                                  left_size=left_files[name]["size"],
                                                  left_mtime=left_files[name]["mtime"]))
                stats["left_only"] += 1
            elif name not in left_files and name in right_files:
                entries.append(DirectoryDiffEntry(name=name, status=FileStatus.RIGHT_ONLY,
                                                  right_path=right_full,
                                                  right_size=right_files[name]["size"],
                                                  right_mtime=right_files[name]["mtime"]))
                stats["right_only"] += 1
            else:
                # Both exist — compare
                l_info = left_files[name]
                r_info = right_files[name]

                # Fast check: same size + same mtime
                if l_info["size"] == r_info["size"] and l_info["mtime"] == r_info["mtime"]:
                    entries.append(DirectoryDiffEntry(name=name, status=FileStatus.SAME,
                                                      left_path=left_full, right_path=right_full,
                                                      left_size=l_info["size"], right_size=r_info["size"],
                                                      left_mtime=l_info["mtime"], right_mtime=r_info["mtime"]))
                    stats["same"] += 1
                elif l_info["size"] == r_info["size"]:
                    # Same size, different mtime — do content comparison
                    if self._skip_size > 0 and l_info["size"] > self._skip_size:
                        entries.append(DirectoryDiffEntry(name=name, status=FileStatus.SKIPPED,
                                                          left_path=left_full, right_path=right_full,
                                                          left_size=l_info["size"], right_size=r_info["size"],
                                                          left_mtime=l_info["mtime"], right_mtime=r_info["mtime"]))
                        stats["skipped"] += 1
                    else:
                        try:
                            identical = filecmp.cmp(left_full, right_full, shallow=False)
                        except Exception:
                            identical = False
                        status = FileStatus.SAME if identical else FileStatus.DIFFERENT
                        entries.append(DirectoryDiffEntry(name=name,
                                                          status=status,
                                                          left_path=left_full, right_path=right_full,
                                                          left_size=l_info["size"], right_size=r_info["size"],
                                                          left_mtime=l_info["mtime"], right_mtime=r_info["mtime"]))
                        if identical:
                            stats["same"] += 1
                        else:
                            stats["different"] += 1
                else:
                    entries.append(DirectoryDiffEntry(name=name, status=FileStatus.DIFFERENT,
                                                      left_path=left_full, right_path=right_full,
                                                      left_size=l_info["size"], right_size=r_info["size"],
                                                      left_mtime=l_info["mtime"], right_mtime=r_info["mtime"]))
                    stats["different"] += 1

        return DirectoryDiffResult(
            left_dir=left_dir, right_dir=right_dir,
            entries=entries,
            total_same=stats["same"],
            total_different=stats["different"],
            total_left_only=stats["left_only"],
            total_right_only=stats["right_only"],
            total_skipped=stats["skipped"],
        )

    def _collect_files(self, base: Path) -> dict[str, dict[str, float]]:
        """Collect all files under *base*, returning {relative_path: {size, mtime}}."""
        result: dict[str, dict[str, float]] = {}
        if not base.is_dir():
            return result
        for root, _dirs, files in os.walk(str(base)):
            for fname in files:
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, str(base))
                if self._extensions is not None:
                    ext = os.path.splitext(fname)[1].lower().lstrip(".")
                    if ext not in self._extensions:
                        continue
                try:
                    st = os.stat(full)
                    result[rel] = {"size": st.st_size, "mtime": st.st_mtime}
                except OSError:
                    pass
        return result