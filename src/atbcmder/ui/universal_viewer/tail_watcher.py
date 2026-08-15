"""File tail watcher for real-time log monitoring in Universal Viewer."""
from __future__ import annotations

import os
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtCore import QFileSystemWatcher


class FileTailWatcher(QObject):
    """Watches a file for append operations, truncation/rotation, and deletion.
    
    Combines QFileSystemWatcher with a periodic QTimer heartbeat (500ms) to reliably
    detect file modifications across all platforms and filesystem types.
    """

    tail_appended = Signal(str)
    file_truncated = Signal()
    file_deleted = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._filepath: str = ""
        self._offset: int = 0
        self._encoding: str = "utf-8"
        self._is_tailing: bool = False

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.poll_now)

    @property
    def is_tailing(self) -> bool:
        """Return True if tail monitoring is active."""
        return self._is_tailing

    @property
    def current_offset(self) -> int:
        """Return current byte offset in the watched file."""
        return self._offset

    @property
    def filepath(self) -> str:
        """Return path of the watched file."""
        return self._filepath

    @property
    def encoding(self) -> str:
        """Return text encoding used for decoding appended bytes."""
        return self._encoding

    def set_encoding(self, encoding: str) -> None:
        """Update encoding used for decoding tail bytes."""
        self._encoding = encoding or "utf-8"

    def set_offset(self, offset: int) -> None:
        """Manually update byte offset."""
        self._offset = max(0, offset)

    def start_tail(self, filepath: str, initial_offset: int = 0, encoding: str = "utf-8") -> None:
        """Start monitoring filepath for new appended content from initial_offset."""
        if self._is_tailing:
            self.stop_tail()

        self._filepath = os.path.abspath(filepath)
        self._offset = max(0, initial_offset)
        self._encoding = encoding or "utf-8"
        self._is_tailing = True

        if os.path.exists(self._filepath):
            self._watcher.addPath(self._filepath)

        self._timer.start()

    def stop_tail(self) -> None:
        """Stop tail monitoring and release file system watchers."""
        self._is_tailing = False
        self._timer.stop()

        watched_files = self._watcher.files()
        if watched_files:
            self._watcher.removePaths(watched_files)

    def poll_now(self) -> None:
        """Check the watched file immediately for size changes, truncation, or deletion."""
        if not self._is_tailing or not self._filepath:
            return

        if not os.path.exists(self._filepath):
            watched_files = self._watcher.files()
            if self._filepath in watched_files:
                self._watcher.removePath(self._filepath)
            self.file_deleted.emit()
            return

        # Ensure file is registered in QFileSystemWatcher
        if self._filepath not in self._watcher.files():
            self._watcher.addPath(self._filepath)

        try:
            stat = os.stat(self._filepath)
            current_size = stat.st_size
        except OSError:
            return

        if current_size < self._offset:
            # File was truncated or rotated
            self._offset = 0
            self.file_truncated.emit()
        elif current_size > self._offset:
            # New bytes appended
            read_bytes = b""
            try:
                with open(self._filepath, "rb") as f:
                    f.seek(self._offset)
                    read_bytes = f.read(current_size - self._offset)
                    self._offset = f.tell()
            except OSError:
                return

            if read_bytes:
                text = read_bytes.decode(self._encoding, errors="replace")
                self.tail_appended.emit(text)

    def _on_file_changed(self, path: str) -> None:
        """Handler for QFileSystemWatcher fileChanged signal."""
        if not self._is_tailing:
            return
        # Re-add path if removed by OS on modification
        if self._filepath and os.path.exists(self._filepath) and self._filepath not in self._watcher.files():
            self._watcher.addPath(self._filepath)
        self.poll_now()
