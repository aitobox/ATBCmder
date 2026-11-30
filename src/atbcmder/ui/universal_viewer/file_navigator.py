"""File navigator for switching between files in the same directory or list in Universal Viewer."""
from __future__ import annotations

import os
import re


def _natural_sort_key(s: str) -> list[int | str]:
    """Natural sort key for filenames (e.g., file2 before file10)."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", s)]


class ViewerFileNavigator:
    """Manages navigation (next/prev) between files in the current folder or a custom list."""

    def __init__(self, current_path: str = "", file_list: list[str] | None = None) -> None:
        self._file_list: list[str] = []
        self._index: int = -1
        if current_path:
            self.set_context(current_path, file_list)

    @property
    def current_file(self) -> str:
        """Return the absolute path of the currently selected file, or empty string."""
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
        
        If file_list is None or empty, scans parent directory for regular files
        sorted naturally.
        """
        if not current_path:
            self._file_list = []
            self._index = -1
            return

        norm_curr = os.path.abspath(os.path.normpath(current_path))

        if file_list is not None and len(file_list) > 0:
            norm_list = [os.path.abspath(os.path.normpath(f)) for f in file_list]
            if norm_curr in norm_list:
                self._file_list = norm_list
                self._index = norm_list.index(norm_curr)
            else:
                self._file_list = [norm_curr] + norm_list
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

    def has_next(self) -> bool:
        """Return True if there is a next file in the list."""
        return self._index >= 0 and self._index + 1 < len(self._file_list)

    def has_prev(self) -> bool:
        """Return True if there is a previous file in the list."""
        return self._index > 0 and len(self._file_list) > 0

    def next_file(self) -> str | None:
        """Advance to the next file and return its path, or None if at the end."""
        if self.has_next():
            self._index += 1
            return self._file_list[self._index]
        return None

    def prev_file(self) -> str | None:
        """Move to the previous file and return its path, or None if at the beginning."""
        if self.has_prev():
            self._index -= 1
            return self._file_list[self._index]
        return None
