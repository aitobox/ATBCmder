"""File navigator for switching between files in the same directory or list in Universal Viewer.

Local paths are normalised to absolute paths; ``scheme://`` URIs (network and
archive VFS entries) are kept verbatim because ``os.path.abspath`` would turn
``vfs://...`` into a bogus local path.  Navigation can optionally wrap around
the ends of the list.
"""
from __future__ import annotations

import os
import re

#: Bytes read ahead from neighbouring files to warm the OS cache.
PREFETCH_BYTES = 256 * 1024


def _natural_sort_key(s: str) -> list[int | str]:
    """Natural sort key for filenames (e.g., file2 before file10)."""
    # Digit runs sit at the odd indices; str.isdigit also accepts '²', which int() rejects.
    return [int(part) if i % 2 else part.lower() for i, part in enumerate(re.split(r"(\d+)", s))]


def is_uri(path: str) -> bool:
    """True for ``scheme://`` paths (VFS entries) that must not be normalised."""
    return "://" in path


def normalize_viewer_path(path: str) -> str:
    """Absolute local path, or the URI unchanged."""
    if is_uri(path):
        return path
    return os.path.abspath(os.path.normpath(path))


class ViewerFileNavigator:
    """Manages navigation (next/prev) between files in the current folder or a custom list."""

    def __init__(self, current_path: str = "", file_list: list[str] | None = None,
                 *, wrap: bool = False) -> None:
        self._file_list: list[str] = []
        self._index: int = -1
        self.wrap: bool = wrap
        if current_path:
            self.set_context(current_path, file_list)

    @property
    def current_file(self) -> str:
        """Return the path of the currently selected file, or empty string."""
        if 0 <= self._index < len(self._file_list):
            return self._file_list[self._index]
        return ""

    @property
    def current_index(self) -> int:
        """Return 0-based index of current file, or -1 if empty."""
        return self._index

    @property
    def total_files(self) -> int:
        """Return total number of navigable files."""
        return len(self._file_list)

    @property
    def file_list(self) -> list[str]:
        """Return a copy of the current file list."""
        return list(self._file_list)

    def set_context(self, current_path: str, file_list: list[str] | None = None) -> None:
        """Set the navigation context with a current file path and an optional file list.

        If file_list is None or empty, scans the parent directory of a local
        path for regular files sorted naturally.  A URI without a list is
        navigable on its own only.
        """
        if not current_path:
            self._file_list = []
            self._index = -1
            return

        norm_curr = normalize_viewer_path(current_path)

        if file_list is not None and len(file_list) > 0:
            norm_list = [normalize_viewer_path(f) for f in file_list]
            if norm_curr in norm_list:
                self._file_list = norm_list
                self._index = norm_list.index(norm_curr)
            else:
                self._file_list = [norm_curr] + norm_list
                self._index = 0
            return

        if is_uri(norm_curr):
            self._file_list = [norm_curr]
            self._index = 0
            return

        # Scan parent directory
        parent_dir = os.path.dirname(norm_curr)
        if os.path.isdir(parent_dir):
            try:
                entries = os.listdir(parent_dir)
            except OSError:
                entries = []

            files: list[str] = []
            for entry in entries:
                full_path = os.path.join(parent_dir, entry)
                try:
                    if os.path.isfile(full_path):
                        files.append(full_path)
                except OSError:  # Unreadable entry: leave it out of navigation.
                    continue

            files.sort(key=lambda p: _natural_sort_key(os.path.basename(p)))
            self._file_list = [os.path.abspath(f) for f in files]

            if norm_curr in self._file_list:
                self._index = self._file_list.index(norm_curr)
            elif os.path.isfile(norm_curr):
                self._file_list.append(norm_curr)
                self._file_list.sort(key=lambda p: _natural_sort_key(os.path.basename(p)))
                self._index = self._file_list.index(norm_curr)
            elif self._file_list:
                self._index = 0
            else:
                self._index = -1
        else:
            self._file_list = [norm_curr] if os.path.isfile(norm_curr) else []
            self._index = 0 if self._file_list else -1

    def select(self, path: str) -> None:
        """Make *path* current, inserting it after the current file if unknown."""
        norm = normalize_viewer_path(path)
        if norm in self._file_list:
            self._index = self._file_list.index(norm)
            return
        self._index = self._index + 1 if self._index >= 0 else 0
        self._file_list.insert(self._index, norm)

    def has_next(self) -> bool:
        """Return True if there is a next file in the list."""
        if self.wrap:
            return len(self._file_list) > 1
        return self._index >= 0 and self._index + 1 < len(self._file_list)

    def has_prev(self) -> bool:
        """Return True if there is a previous file in the list."""
        if self.wrap:
            return len(self._file_list) > 1
        return self._index > 0 and len(self._file_list) > 0

    def peek_next(self) -> str | None:
        """Return the file next_file() would open, without moving."""
        if not self.has_next():
            return None
        return self._file_list[(self._index + 1) % len(self._file_list)]

    def peek_prev(self) -> str | None:
        """Return the file prev_file() would open, without moving."""
        if not self.has_prev():
            return None
        return self._file_list[(self._index - 1) % len(self._file_list)]

    def next_file(self) -> str | None:
        """Advance to the next file and return its path, or None if at the end."""
        target = self.peek_next()
        if target is not None:
            self._index = (self._index + 1) % len(self._file_list)
        return target

    def prev_file(self) -> str | None:
        """Move to the previous file and return its path, or None if at the beginning."""
        target = self.peek_prev()
        if target is not None:
            self._index = (self._index - 1) % len(self._file_list)
        return target


def prefetch_file_head(path: str, limit: int = PREFETCH_BYTES) -> int:
    """Read the first *limit* bytes of a local regular file; return bytes read.

    Only warms the OS page cache so the next panel load is fast; errors and
    non-regular files (FIFOs, devices, URIs) are ignored.
    """
    if is_uri(path):
        return 0
    try:
        import stat
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode):
            return 0
        with open(path, "rb", buffering=0) as handle:
            return len(handle.read(limit))
    except OSError:  # Prefetch is best-effort; the viewer reports real errors.
        return 0
