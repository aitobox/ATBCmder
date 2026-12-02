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
from typing import IO, Optional

import codecs
import difflib
import errno
import filecmp
import hashlib
import io
import logging
import os
import re
import stat

from atbcmder.core.i18n import safe_tr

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


_SAMPLE_SIZE = 8192


def _decodes(sample: bytes, encoding: str, truncated: bool) -> bool:
    """Return True if *sample* decodes cleanly.

    When the sample is only a prefix of the file, an incomplete multibyte
    sequence at its end is tolerated (incremental decoder, ``final=False``).
    """
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        decoder.decode(sample, final=not truncated)
    except UnicodeDecodeError:
        return False
    return True


def _stat_regular(path: str) -> os.stat_result | None:
    """Return stat result if *path* resolves to a regular file, else None."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st if stat.S_ISREG(st.st_mode) else None


def _open_regular_rb(path: str) -> IO[bytes]:
    """Open *path* for binary reading, refusing FIFOs and special files."""
    if open is io.open and hasattr(os, "O_NONBLOCK"):
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            fst = os.fstat(fd)
            if not stat.S_ISREG(fst.st_mode):
                raise OSError(errno.EINVAL, "Not a regular file", path)
        except BaseException:
            os.close(fd)
            raise
        return os.fdopen(fd, "rb")
    return open(path, "rb")


def _detect_utf16_attributes(sample: bytes, encoding: str, truncated: bool) -> tuple[bool, str, str]:
    """Decode a UTF-16 BOM sample and determine binary status and line ending."""
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        decoded = decoder.decode(sample, final=not truncated)
    except UnicodeDecodeError:
        return True, encoding, "\n"
    if "\x00" in decoded or any(
        ord(ch) < 32 and ch not in ("\t", "\n", "\r", "\f", "\v", "\x1b")
        for ch in decoded
    ):
        return True, encoding, "\n"
    newline = "\r\n" if "\r\n" in decoded else ("\r" if "\r" in decoded else "\n")
    return False, encoding, newline


def detect_file_attributes(path: str) -> tuple[bool, str, str]:
    """Detect if file is binary, its encoding, and its predominant line ending ('\r\n' or '\n').

    Returns (is_binary, encoding, newline).
    """
    if _stat_regular(path) is None:
        return False, "utf-8", "\n"

    try:
        with _open_regular_rb(path) as f:
            sample = f.read(_SAMPLE_SIZE)
            # A full sample may end mid-way through a multibyte sequence.
            truncated = len(sample) == _SAMPLE_SIZE and bool(f.read(1))
    except Exception as exc:
        logger.warning("Failed to inspect %s: %s", path, exc)
        return False, "utf-8", "\n"

    if not sample:
        return False, "utf-8", "\n"

    # Check UTF-16 BOMs before raw NUL-byte rejection so UTF-16 text is not
    # misclassified as binary.
    if sample.startswith(b"\xff\xfe"):
        return _detect_utf16_attributes(sample, "utf-16-le", truncated)
    if sample.startswith(b"\xfe\xff"):
        return _detect_utf16_attributes(sample, "utf-16-be", truncated)

    # Binary check: null bytes in sample indicate binary data
    is_binary = b"\x00" in sample

    # Line ending detection
    newline = "\r\n" if b"\r\n" in sample else "\n"

    # Encoding detection
    if sample.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
    elif _decodes(sample, "utf-8", truncated):
        encoding = "utf-8"
    elif _decodes(sample, "gb18030", truncated):
        encoding = "gb18030"
    else:
        encoding = "latin-1"

    return is_binary, encoding, newline


def compute_inline_diff(left_str: str, right_str: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Compute character ranges of differences between two strings.

    Returns (left_diff_ranges, right_diff_ranges) where each range is (char_start, char_end).
    """
    if left_str == right_str:
        return [], []

    matcher = difflib.SequenceMatcher(None, left_str, right_str, autojunk=False)
    left_ranges: list[tuple[int, int]] = []
    right_ranges: list[tuple[int, int]] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i1 < i2:
            left_ranges.append((i1, i2))
        if j1 < j2:
            right_ranges.append((j1, j2))

    return left_ranges, right_ranges


_LINE_BREAK_RE = re.compile(r"\r\n|\r|\n")


def _predominant_newline(text: str, default: str) -> str:
    """Return the most frequent line ending in *text* ('\r\n', '\n' or '\r')."""
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if crlf == lf == cr == 0:
        return default
    best = max(crlf, lf, cr)
    if crlf == best:
        return "\r\n"
    return "\n" if lf == best else "\r"


@dataclass
class TextFileContent:
    """Decoded text file plus what is needed to save it back faithfully."""

    lines: list[str]
    encoding: str
    newline: str
    is_binary: bool = False
    is_truncated: bool = False
    final_newline: bool = False
    lossy: bool = False


class TextDiffer:
    """Text file comparison using ``difflib``."""

    MAX_DIFF_FILE_SIZE = 50 * 1024 * 1024  # 50 MB
    MAX_DIFF_LINES = 100000  # Safe cap to prevent SequenceMatcher O(N^2) GUI freezes

    @classmethod
    def read_file_safe(cls, path: str, encoding: str | None = None) -> tuple[list[str], str, str, bool, bool]:
        """Safely read lines from file with attributes.

        Returns (lines, encoding, newline, is_binary, is_truncated).
        """
        info = cls.read_file_info(path, encoding)
        return info.lines, info.encoding, info.newline, info.is_binary, info.is_truncated

    @classmethod
    def read_file_info(cls, path: str, encoding: str | None = None) -> TextFileContent:
        """Read a text file and describe how to write it back without loss.

        The whole file is decoded strictly. When that fails the lines are decoded with
        replacement characters for display only and ``lossy`` is set, so callers must
        not save them over the original. The newline is the predominant style across the
        whole file and ``final_newline`` records whether the last line was terminated.
        """
        st = _stat_regular(path)
        is_binary, detected_enc, newline = detect_file_attributes(path)
        if encoding is None:
            encoding = detected_enc
        info = TextFileContent([], encoding, newline, is_binary)
        if is_binary or st is None:
            return info

        try:
            size = st.st_size
            if size > cls.MAX_DIFF_FILE_SIZE:
                info.lines = [safe_tr("[File '%s' exceeds maximum diff size limit]", os.path.basename(path))]
                info.is_truncated = True
                return info

            with _open_regular_rb(path) as f:
                raw = f.read()
            try:
                text = raw.decode(encoding)
            except UnicodeDecodeError:
                text = raw.decode(encoding, errors="replace")
                info.lossy = True
            del raw  # do not hold the bytes and the decoded text at once
        except (OSError, LookupError) as exc:
            logger.warning("Failed to read lines from %s: %s", path, exc)
            return info

        info.newline = _predominant_newline(text, newline)
        info.final_newline = text.endswith(("\n", "\r"))
        limit = cls.MAX_DIFF_LINES
        # Stop splitting just past the cap instead of materialising every line.
        lines = _LINE_BREAK_RE.split(text, maxsplit=limit + 1) if text else []
        del text
        if lines and _LINE_BREAK_RE.search(lines[-1]):
            truncated = True  # the tail is an unsplit remainder: well over the cap
        else:
            if info.final_newline:
                lines.pop()
            truncated = len(lines) > limit
        if truncated:
            lines = lines[:limit]
            lines.append(safe_tr("[Truncated: Exceeded %d lines limit]", limit))
            info.is_truncated = True
        info.lines = lines
        return info

    def __init__(self, ignore_whitespace: bool = False, ignore_case: bool = False,
                 ignore_blank: bool = False) -> None:
        self._ignore_ws = ignore_whitespace
        self._ignore_case = ignore_case
        self._ignore_blank = ignore_blank

    def diff_files(self, left_path: str, right_path: str, encoding: str | None = None) -> TextDiffResult:
        """Compare two text files and return structured diff."""
        left_lines = self._read_lines(left_path, encoding)
        right_lines = self._read_lines(right_path, encoding)

        return self.diff_lines(left_lines, right_lines, left_path, right_path)

    @staticmethod
    def _map_range(idx1: int, idx2: int, index_map: list[int], total_lines: int) -> tuple[int, int]:
        """Convert filtered slice [idx1:idx2] back to original 0-indexed slice [orig_i1:orig_i2]."""
        if idx1 == idx2:
            if not index_map:
                pos = 0
            elif idx1 <= 0:
                pos = 0
            elif idx1 >= len(index_map):
                pos = total_lines
            else:
                pos = index_map[idx1]
            return pos, pos
        else:
            orig_1 = index_map[idx1]
            orig_2 = index_map[idx2 - 1] + 1
            return orig_1, orig_2

    def diff_lines(self, left_lines: list[str], right_lines: list[str],
                   left_path: str = "", right_path: str = "") -> TextDiffResult:
        """Compare two pre-read line lists."""
        # Apply filters
        cmp_left, map_left = self._filter_lines(left_lines)
        cmp_right, map_right = self._filter_lines(right_lines)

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

            orig_i1, orig_i2 = self._map_range(i1, i2, map_left, len(left_lines))
            orig_j1, orig_j2 = self._map_range(j1, j2, map_right, len(right_lines))

            hunks.append(DiffHunk(
                diff_type=dt,
                left_start=orig_i1 + 1,
                left_end=orig_i2,
                right_start=orig_j1 + 1,
                right_end=orig_j2,
                left_lines=left_lines[orig_i1:orig_i2],
                right_lines=right_lines[orig_j1:orig_j2],
            ))

        return TextDiffResult(
            hunks=hunks,
            left_path=left_path,
            right_path=right_path,
            identical=len(hunks) == 0,
            total_left_lines=len(left_lines),
            total_right_lines=len(right_lines),
        )

    def _read_lines(self, path: str, encoding: str | None = None) -> list[str]:
        lines, _, _, _, _ = self.read_file_safe(path, encoding=encoding)
        return lines

    def _filter_lines(self, lines: list[str]) -> tuple[list[str], list[int]]:
        """Apply ignore filters to produce comparison lines and index map."""
        if not (self._ignore_ws or self._ignore_case or self._ignore_blank):
            # Nothing to normalise: compare the lines as-is without copying them.
            return lines, list(range(len(lines)))
        result: list[str] = []
        index_map: list[int] = []
        for orig_idx, line in enumerate(lines):
            l = line
            if self._ignore_ws:
                l = l.strip()
            if self._ignore_case:
                l = l.lower()
            if self._ignore_blank and l.strip() == "":
                continue
            result.append(l)
            index_map.append(orig_idx)
        return result, index_map

    def unified_diff(self, left_path: str, right_path: str, encoding: str | None = None,
                     context: int = 3) -> list[str]:
        """Return unified diff output as a list of lines."""
        left_lines = self._read_lines(left_path, encoding)
        right_lines = self._read_lines(right_path, encoding)
        cmp_left, _ = self._filter_lines(left_lines)
        cmp_right, _ = self._filter_lines(right_lines)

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
        left_st = _stat_regular(left_path)
        right_st = _stat_regular(right_path)
        left_size = left_st.st_size if left_st is not None else 0
        right_size = right_st.st_size if right_st is not None else 0

        if left_st is None or right_st is None:
            return BinaryDiffResult(
                left_path=left_path,
                right_path=right_path,
                identical=False,
                left_size=left_size,
                right_size=right_size,
                first_diff_offset=0 if left_size == right_size else min(left_size, right_size),
            )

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
        return self.file_hash(left) == self.file_hash(right)

    def file_hash(self, path: str) -> str:
        """Calculate SHA256 hash of a file."""
        if _stat_regular(path) is None:
            return ""
        h = hashlib.sha256()
        try:
            with _open_regular_rb(path) as f:
                while True:
                    chunk = f.read(self.CHUNK_SIZE)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.hexdigest()
        except OSError:
            return ""

    _file_hash = file_hash

    def _find_first_diff(self, left: str, right: str) -> int:
        """Returns the byte offset of the first difference, or -1 if identical."""
        if _stat_regular(left) is None or _stat_regular(right) is None:
            return 0
        try:
            with _open_regular_rb(left) as lf, _open_regular_rb(right) as rf:
                offset = 0
                while True:
                    lc = lf.read(self.CHUNK_SIZE)
                    rc = rf.read(self.CHUNK_SIZE)
                    if not lc and not rc:
                        return -1
                    if lc == rc:  # C-speed block compare; only scan blocks that differ
                        offset += len(lc)
                        continue
                    if len(lc) != len(rc):
                        return offset + min(len(lc), len(rc))
                    for i in range(len(lc)):
                        if lc[i] != rc[i]:
                            return offset + i
                    offset += len(lc)
        except OSError:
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
                        if _stat_regular(left_full) is None or _stat_regular(right_full) is None:
                            identical = False
                        else:
                            try:
                                identical = filecmp.cmp(left_full, right_full, shallow=False)
                            except OSError:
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
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                result[rel] = {"size": st.st_size, "mtime": st.st_mtime}
        return result