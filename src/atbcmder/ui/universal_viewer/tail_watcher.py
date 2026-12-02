"""File tail watcher for real-time log monitoring in Universal Viewer."""
from __future__ import annotations

import codecs
import os
import stat
from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

MAX_POLL_READ_BYTES: int = 2 * 1024 * 1024


class FileTailWatcher(QObject):
    """Watches a file for append operations, truncation/rotation, and deletion.

    Combines QFileSystemWatcher with a periodic QTimer heartbeat (500ms) to reliably
    detect file modifications across all platforms and filesystem types.
    """

    MAX_POLL_READ_BYTES: int = MAX_POLL_READ_BYTES

    tail_appended = Signal(str)
    file_truncated = Signal()
    file_rotated = Signal()
    file_deleted = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._filepath: str = ""
        self._offset: int = 0
        self._encoding: str = "utf-8"
        self._is_tailing: bool = False
        self._decoder: codecs.IncrementalDecoder = self._make_decoder(self._encoding)
        self._last_inode: tuple[int, int] | None = None
        self._last_mtime_ns: int | None = None
        self._was_missing: bool = False

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.poll_now)

    @staticmethod
    def _make_decoder(encoding: str) -> codecs.IncrementalDecoder:
        """Create an incremental decoder for *encoding*, falling back to UTF-8 if unknown."""
        try:
            return codecs.getincrementaldecoder(encoding or "utf-8")(errors="replace")
        except LookupError:
            return codecs.getincrementaldecoder("utf-8")(errors="replace")

    def _reset_decoder(self) -> None:
        """Reset incremental decoder state so stale incomplete bytes are discarded."""
        self._decoder = self._make_decoder(self._encoding)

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
        self._reset_decoder()

    def set_offset(self, offset: int) -> None:
        """Manually update byte offset."""
        self._offset = max(0, offset)
        self._reset_decoder()

    def start_tail(self, filepath: str, initial_offset: int = 0, encoding: str = "utf-8") -> None:
        """Start monitoring filepath for new appended content from initial_offset."""
        if self._is_tailing:
            self.stop_tail()

        self._filepath = os.path.abspath(filepath)
        self._offset = max(0, initial_offset)
        self._encoding = encoding or "utf-8"
        self._reset_decoder()
        self._is_tailing = True
        self._last_inode = None
        self._last_mtime_ns = None
        self._was_missing = False

        if os.path.exists(self._filepath):
            self._watcher.addPath(self._filepath)
            try:
                st = os.stat(self._filepath)
                if stat.S_ISREG(st.st_mode):
                    self._last_inode = (st.st_dev, st.st_ino)
                    self._last_mtime_ns = st.st_mtime_ns
            except OSError:  # file vanished before stat; polling timer will detect recreation
                pass

        self._timer.start()

    def stop_tail(self) -> None:
        """Stop tail monitoring and release file system watchers."""
        self._is_tailing = False
        self._timer.stop()
        self._reset_decoder()
        self._last_inode = None
        self._last_mtime_ns = None
        self._was_missing = False

        watched_files = self._watcher.files()
        if watched_files:
            self._watcher.removePaths(watched_files)

    def _rearm_watcher(self) -> None:
        """Re-register filepath in QFileSystemWatcher so a newly created inode is tracked."""
        if not self._filepath:
            return
        if self._filepath in self._watcher.files():
            self._watcher.removePath(self._filepath)
        if os.path.exists(self._filepath):
            self._watcher.addPath(self._filepath)

    def poll_now(self) -> None:
        """Check the watched file immediately for append, rotation, truncation, or deletion."""
        if not self._is_tailing or not self._filepath:
            return

        if not os.path.exists(self._filepath):
            watched_files = self._watcher.files()
            if self._filepath in watched_files:
                self._watcher.removePath(self._filepath)
            self._was_missing = True
            self.file_deleted.emit()
            return

        # Ensure file is registered in QFileSystemWatcher
        if self._filepath not in self._watcher.files():
            self._watcher.addPath(self._filepath)

        try:
            st = os.stat(self._filepath)
            if not stat.S_ISREG(st.st_mode):
                return
            current_size = st.st_size
            current_inode = (st.st_dev, st.st_ino)
            current_mtime_ns = st.st_mtime_ns
        except OSError:  # file briefly missing (log rotation): wait for the next change event
            return

        # Detect inode change (log rotation via rename + create) or file recreation after delete
        if self._was_missing or (self._last_inode is not None and current_inode != self._last_inode):
            self._was_missing = False
            self._last_inode = current_inode
            self._last_mtime_ns = current_mtime_ns
            self._offset = 0
            self._reset_decoder()
            self._rearm_watcher()
            self.file_rotated.emit()
            return

        if self._last_inode is None:
            self._last_inode = current_inode
        self._last_mtime_ns = current_mtime_ns

        if current_size < self._offset:
            # File was truncated in-place
            self._offset = 0
            self._reset_decoder()
            self.file_truncated.emit()
        elif current_size > self._offset:
            # New bytes appended (bounded per-poll read so huge appends don't freeze GUI)
            read_bytes = b""
            to_read = min(current_size - self._offset, self.MAX_POLL_READ_BYTES)
            try:
                with open(self._filepath, "rb") as f:
                    f.seek(self._offset)
                    read_bytes = f.read(to_read)
                    self._offset = f.tell()
            except OSError:  # File rotated or briefly locked; retried on the next poll.
                return

            if read_bytes:
                text = self._decoder.decode(read_bytes, final=False)
                if text:
                    self.tail_appended.emit(text)

    def _on_file_changed(self, path: str) -> None:
        """Handler for QFileSystemWatcher fileChanged signal."""
        if not self._is_tailing:
            return
        # Re-add path if removed by OS on modification
        if self._filepath and os.path.exists(self._filepath) and self._filepath not in self._watcher.files():
            self._watcher.addPath(self._filepath)
        self.poll_now()
