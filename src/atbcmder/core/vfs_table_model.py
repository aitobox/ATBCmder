"""
VFS Table Model and Directory Fetch Worker for ATBCmder.

Provides asynchronous directory loading via DirectoryFetchWorker (QThread)
and a Qt Table Model VfsTableModel (QAbstractTableModel) for rendering
virtual / remote file systems.
"""

from __future__ import annotations

import datetime
import logging
import threading
import weakref
from typing import Any
import fsspec

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, Qt, QThread, Signal

from atbcmder.core.fs_model import FileEntry
from atbcmder.core.i18n import tr
from atbcmder.utils.qt_utils import safe_disconnect


from atbcmder.vfs.vfs_manager import make_vfs_uri

logger = logging.getLogger(__name__)
_INVALID_INDEX = QModelIndex()


def _parse_detail_entry(item: dict[str, Any] | str, root_path: str) -> FileEntry:
    """Construct a FileEntry from an fsspec ls detail item or string path."""
    if isinstance(item, str):
        item_path = item
        basename = item_path.rstrip("/").split("/")[-1] or item_path
        vfs_full = make_vfs_uri(root_path, item_path)
        return FileEntry.virtual(name=basename, is_dir=False, size=0, mtime=0.0, path=vfs_full)

    item_path = str(item.get("name", ""))
    if item_path:
        basename = item_path.rstrip("/").split("/")[-1] or item_path
    else:
        basename = ""

    entry_type = str(item.get("type", "file"))
    is_dir = entry_type in ("directory", "dir") or bool(item.get("is_dir", False))

    raw_size = item.get("size", 0)
    if is_dir:
        size = -1
    else:
        try:
            size = int(raw_size if raw_size is not None else 0)
        except (ValueError, TypeError):
            size = 0

    raw_mtime = item.get("mtime", item.get("created", item.get("modified", 0.0)))
    if hasattr(raw_mtime, "timestamp"):
        mtime = float(raw_mtime.timestamp())
    elif raw_mtime is not None:
        try:
            mtime = float(raw_mtime)
        except (ValueError, TypeError):
            mtime = 0.0
    else:
        mtime = 0.0

    vfs_full = make_vfs_uri(root_path, item_path)
    return FileEntry.virtual(name=basename, is_dir=is_dir, size=size, mtime=mtime, path=vfs_full)


_active_fetch_workers: set['DirectoryFetchWorker'] = set()
_FS_LOCKS_GUARD = threading.Lock()
_FS_LOCKS: weakref.WeakKeyDictionary[Any, threading.RLock] = weakref.WeakKeyDictionary()
_FALLBACK_FS_LOCKS: dict[int, threading.RLock] = {}


def _lock_for_fs(fs: Any) -> threading.RLock:
    """Return a per-filesystem RLock so overlapping fetches never share one socket concurrently."""
    with _FS_LOCKS_GUARD:
        try:
            lock = _FS_LOCKS.get(fs)
            if lock is None:
                lock = threading.RLock()
                _FS_LOCKS[fs] = lock
            return lock
        except TypeError:
            key = id(fs)
            lock = _FALLBACK_FS_LOCKS.get(key)
            if lock is None:
                lock = threading.RLock()
                _FALLBACK_FS_LOCKS[key] = lock
            return lock

class DirectoryFetchWorker(QThread):
    """
    Background worker thread to list directory contents from an fsspec FileSystem.
    """

    fetch_started = Signal(int)
    fetch_finished = Signal(int, str, list)  # (fetch_id, path, list[FileEntry])
    fetch_failed = Signal(int, str)         # (fetch_id, error_msg)

    def __init__(
        self,
        fs: fsspec.AbstractFileSystem,
        path: str,
        fetch_id: int,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.fs = fs
        self.path = path
        self.fetch_id = fetch_id

    def run(self) -> None:
        self.fetch_started.emit(self.fetch_id)
        try:
            with _lock_for_fs(self.fs):
                raw_details = self.fs.ls(self.path, detail=True)
            if isinstance(raw_details, dict):
                details = list(raw_details.values())
            elif isinstance(raw_details, list):
                details = raw_details
            else:
                details = []

            entries: list[FileEntry] = []
            norm_path = self.path.rstrip("/")
            for item in details:
                entry = _parse_detail_entry(item, self.path)
                if not entry.name or entry.name == ".":
                    continue
                if entry.path.rstrip("/") == norm_path:
                    continue
                entries.append(entry)

            entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
            self.fetch_finished.emit(self.fetch_id, self.path, entries)
        except Exception as e:
            self.fetch_failed.emit(self.fetch_id, str(e))


class VfsTableModel(QAbstractTableModel):
    """
    QAbstractTableModel for fsspec virtual filesystems with async DirectoryFetchWorker.
    """

    model_error = Signal(str)
    loading_changed = Signal(bool)
    path_changed = Signal(str)

    def __init__(
        self,
        fs: fsspec.AbstractFileSystem | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._fs: fsspec.AbstractFileSystem | None = fs
        self._entries: list[FileEntry] = []
        self._current_path: str = ""
        self._is_loading: bool = False
        self._fetch_id: int = 0
        self._worker: DirectoryFetchWorker | None = None
        self._sort_col: int = 0
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    @property
    def current_path(self) -> str:
        return self._current_path

    @property
    def is_loading(self) -> bool:
        return self._is_loading

    @property
    def entries(self) -> list[FileEntry]:
        return self._entries

    def set_filesystem(self, fs: fsspec.AbstractFileSystem | None) -> None:
        self._fs = fs
        self.beginResetModel()
        self._entries = []
        self._current_path = ""
        self.endResetModel()

    def navigate_to(self, path: str) -> None:
        self._start_fetch(path)

    def refresh(self) -> None:
        if self._fs:
            try:
                self._fs.invalidate_cache(self._current_path)
            except Exception as exc:
                logger.debug("VFS cache invalidation failed for %s: %s", self._current_path, exc)  # cache invalidation is best-effort
        self._start_fetch(self._current_path)

    def _start_fetch(self, path: str) -> None:
        if self._fs is None:
            self.model_error.emit(tr("No filesystem available."))
            return

        if self._worker is not None:
            safe_disconnect(self._worker.fetch_finished, self._on_fetch_finished)
            safe_disconnect(self._worker.fetch_failed, self._on_fetch_failed)
            self._worker = None

        self._fetch_id += 1
        fetch_id = self._fetch_id

        self._is_loading = True
        self.loading_changed.emit(True)

        self._worker = DirectoryFetchWorker(self._fs, path, fetch_id)
        _active_fetch_workers.add(self._worker)
        self._worker.fetch_finished.connect(self._on_fetch_finished)
        self._worker.fetch_failed.connect(self._on_fetch_failed)
        
        def _cleanup_worker(w=self._worker):
            _active_fetch_workers.discard(w)
            w.deleteLater()
            
        self._worker.finished.connect(_cleanup_worker)
        self._worker.start()

    def _on_fetch_finished(self, fetch_id: int, path: str, entries: list[FileEntry]) -> None:
        if fetch_id != self._fetch_id:
            return

        self.beginResetModel()
        self._entries = entries
        self._current_path = path
        self._sort_entries()
        self.endResetModel()

        self._is_loading = False
        self.loading_changed.emit(False)
        self.path_changed.emit(path)

    def _on_fetch_failed(self, fetch_id: int, error_msg: str) -> None:
        if fetch_id != self._fetch_id:
            return

        self._is_loading = False
        self.loading_changed.emit(False)
        self.model_error.emit(error_msg)

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        # Remap persistent indexes (current index, selection) by entry so they
        # keep pointing at the same files after the reorder (issue #230).
        old_persistent = self.persistentIndexList()
        tracked = [
            (self._entries[idx.row()], idx.column()) if 0 <= idx.row() < len(self._entries) else None
            for idx in old_persistent
        ]
        self._sort_entries()
        row_of = {id(entry): row for row, entry in enumerate(self._entries)}
        new_persistent = [
            self.index(row_of[id(t[0])], t[1]) if t is not None and id(t[0]) in row_of else QModelIndex()
            for t in tracked
        ]
        self.changePersistentIndexList(old_persistent, new_persistent)
        self.layoutChanged.emit()

    def _sort_entries(self) -> None:
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        col = self._sort_col

        def _dir_prefix(e: FileEntry) -> int:
            p = 0 if e.is_dir else 1
            return (1 - p) if reverse else p

        def key(e: FileEntry):
            prefix = _dir_prefix(e)
            if col == 0:  # Name
                return (prefix, e.name.lower())
            elif col == 1:  # Ext
                return (prefix, e.ext, e.name.lower())
            elif col == 2:  # Size
                sz = e.size if e.size >= 0 else -1
                return (prefix, sz, e.name.lower())
            elif col == 3:  # Date
                return (prefix, e.mtime, e.name.lower())
            return (prefix, e.name.lower())

        parent_entry = None
        rest = []
        for e in self._entries:
            if e.name == "..":
                parent_entry = e
            else:
                rest.append(e)

        rest.sort(key=key, reverse=reverse)
        if parent_entry:
            self._entries = [parent_entry] + rest
        else:
            self._entries = rest

    # ------------------------------------------------------------------
    # QAbstractTableModel implementation
    # ------------------------------------------------------------------

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        default_flags = super().flags(index)
        if not index.isValid():
            return default_flags
        row = index.row()
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            if entry.name != "..":
                default_flags |= Qt.ItemFlag.ItemIsDragEnabled
        return default_flags

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return len(self._entries)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return 4

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            headers = [tr("Name"), tr("Ext"), tr("Size"), tr("Date")]
            if 0 <= section < len(headers):
                return headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None

        row = index.row()
        col = index.column()

        if not (0 <= row < len(self._entries)):
            return None

        entry = self._entries[row]

        if role == Qt.ItemDataRole.UserRole:
            return entry

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return entry.name
            elif col == 1:
                if entry.is_dir:
                    return ""
                return entry.ext
            elif col == 2:
                if entry.is_dir:
                    return "<DIR>"
                return self._format_size(entry.size)
            elif col == 3:
                return self._format_mtime(entry.mtime)

        return None

    def _format_size(self, size: int) -> str:
        if size < 0:
            return ""
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        elif size < 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        else:
            return f"{size / (1024 * 1024 * 1024):.1f} GB"

    def _format_mtime(self, mtime: float) -> str:
        if mtime <= 0:
            return ""
        try:
            dt = datetime.datetime.fromtimestamp(mtime)
            return dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, OSError, OverflowError):
            return ""
