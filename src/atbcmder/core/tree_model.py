"""Lazy directory tree model; child scans run off the GUI thread."""
from __future__ import annotations
import os
from collections import OrderedDict
import logging
import typing
from datetime import datetime
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt, QObject, QFileInfo, Signal
from PySide6.QtGui import QIcon
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import QFileIconProvider
from atbcmder.core.background_call import BackgroundCall
from atbcmder.core.i18n import tr
from .fs_model import FileEntry

# Max time fetchMore() waits synchronously before finishing the scan in the
# background (keeps local expansion instant, network mounts non-blocking).
_FETCH_GRACE_MS = 150
_INVALID_INDEX = QModelIndex()


# Upper bound on per-path icons held by DirTreeModel (LRU-evicted beyond this).
_ICON_CACHE_MAX = 512


def _dir_entry_is_dir(de: os.DirEntry) -> bool:
    """Mirror FileEntry's is_dir resolution (follow symlinks, fall back to lstat)."""
    try:
        return de.is_dir(follow_symlinks=True)
    except OSError:
        try:
            return de.is_dir(follow_symlinks=False)
        except OSError:
            return False


def _scan_entries(path: str, show_files: bool) -> list[FileEntry]:
    """Scan *path* for tree children.  Safe to call from a worker thread."""
    entries: list[FileEntry] = []
    if path.startswith("vfs://"):
        # VFS browsing in the tree is not supported yet. Do NOT call
        # get_driver() here: it only understands archive suffixes and
        # raises ValueError for network VFS URLs (sftp://, ftp://, ...).
        return entries
    try:
        with os.scandir(path) as it:
            for de in it:
                if not show_files and not _dir_entry_is_dir(de):
                    continue  # skip the lstat + owner lookup for files we would drop
                e = FileEntry(entry=de)
                if show_files or e.is_dir:
                    entries.append(e)
    except OSError as e:
        logging.error(f"Failed to access directory {path}: {e}")
    return entries

class TreeNode:
    __slots__ = ('entry', 'parent', 'children', 'fetched', 'loading', 'row_index')

    def __init__(self, entry: FileEntry, parent: TreeNode | None = None, row_index: int = 0):
        self.entry = entry
        self.parent = parent
        self.children: list[TreeNode] = []
        self.fetched = False
        self.loading = False
        self.row_index = row_index

    def child_count(self) -> int:
        return len(self.children)
        
    def child(self, row: int) -> TreeNode | None:
        if 0 <= row < len(self.children):
            return self.children[row]
        return None
        
    def row(self) -> int:
        return self.row_index

class DirTreeModel(QAbstractItemModel):
    # Emitted with the last path requested via index_from_path() once a
    # background scan it was waiting for has completed; re-query to continue.
    path_ready = Signal(str)

    def __init__(self, root_path: str = "/", show_files: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.show_files = show_files
        self.icon_provider = QFileIconProvider()
        self.sort_column = 0
        self.sort_order = Qt.SortOrder.AscendingOrder
        self._icon_cache: OrderedDict[str, QIcon] = OrderedDict()
        # In-flight background scans (kept alive until they report back).
        self._pending_fetches: set[BackgroundCall] = set()
        # Path whose resolution is waiting for an in-flight scan.
        self._pending_sync_path: str | None = None
        self.root_entry = FileEntry(filepath=root_path, display_name=os.path.basename(root_path) or "/")
        self.root_node = TreeNode(self.root_entry)
        
        entries = self._fetch_children(self.root_node)
        for row_idx, e in enumerate(entries):
            self.root_node.children.append(TreeNode(e, self.root_node, row_idx))
        self.root_node.fetched = True

    def _get_sort_key(self, entry: FileEntry) -> typing.Any:
        if self.sort_column == 0:
            return entry.name.lower()
        elif self.sort_column == 1:
            return entry.mtime
        elif self.sort_column == 2:
            return entry.size
        elif self.sort_column == 3:
            ext = getattr(entry, "ext", os.path.splitext(entry.name)[1].lstrip(".")).lower()
            return ext
        return entry.name.lower()

    def _fetch_children(self, node: TreeNode) -> list[FileEntry]:
        """Synchronously scan and sort the children of *node*."""
        return self._sort_entries(_scan_entries(node.entry.path, self.show_files))

    def _sort_entries(self, entries: list[FileEntry]) -> list[FileEntry]:
        reverse = (self.sort_order == Qt.SortOrder.DescendingOrder)
        entries.sort(key=self._get_sort_key, reverse=reverse)
        from atbcmder.core.config import Config
        folder_mode = Config().get("view", "sort_folder_mode", default="folders_first")
        if folder_mode == "files_first":
            entries.sort(key=lambda x: x.is_dir)
        elif folder_mode != "mixed":
            entries.sort(key=lambda x: not x.is_dir)
        return entries

    def index(self, row: int, column: int, parent: QModelIndex = _INVALID_INDEX) -> QModelIndex:
        if not self.hasIndex(row, column, parent): return QModelIndex()
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        child_node = parent_node.child(row)
        if child_node:
            return self.createIndex(row, column, child_node)
        return QModelIndex()

    def index_from_path(self, path: str) -> QModelIndex:
        """Return the index for *path*, expanding segments without blocking the GUI.

        Unscanned segments are fetched with :meth:`fetchMore` (short synchronous
        grace period, then background).  When a segment is still loading, an
        invalid index is returned and :attr:`path_ready` is emitted with *path*
        once the scan completes, so the caller can retry.
        """
        from pathlib import Path
        self._pending_sync_path = None  # a newer request supersedes older ones
        target = os.path.normpath(path)
        root = os.path.normpath(self.root_node.entry.path)
        if target == root:
            return QModelIndex()
            
        try:
            rel = os.path.relpath(target, root)
            if rel.startswith(".."):
                return QModelIndex()
        except ValueError:
            return QModelIndex()
            
        parts = Path(rel).parts
        current_idx = QModelIndex()
        current_node = self.root_node
        
        for part in parts:
            if not current_node.fetched:
                self.fetchMore(current_idx)
                if not current_node.fetched:
                    # Still scanning (slow or network mount): resume on completion.
                    self._pending_sync_path = path
                    return QModelIndex()
            found = False
            for row, child in enumerate(current_node.children):
                if child.entry.name == part:
                    current_idx = self.index(row, 0, current_idx)
                    current_node = child
                    found = True
                    break
            if not found:
                return QModelIndex()
                
        return current_idx

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid(): return QModelIndex()
        child_node = index.internalPointer()
        parent_node = child_node.parent
        if parent_node == self.root_node or not parent_node:
            return QModelIndex()
        return self.createIndex(parent_node.row(), 0, parent_node)

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.child_count()

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 4

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> typing.Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            headers = [tr("Name"), tr("Date Modified"), tr("Size"), tr("Type")]
            if 0 <= section < 4:
                return headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> typing.Any:
        if not index.isValid(): return None
        node = index.internalPointer()
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return node.entry.name
            elif col == 1:
                return datetime.fromtimestamp(node.entry.mtime).strftime("%Y/%m/%d %H:%M") if node.entry.mtime else ""
            elif col == 2:
                if node.entry.is_dir or node.entry.size < 0:
                    return ""
                size = float(node.entry.size)
                for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
                    if size < 1024:
                        return f"{int(size)} {unit}" if unit == 'B' else f"{size:.1f} {unit}"
                    size /= 1024.0
                return f"{size:.1f} PB"
            elif col == 3:
                if node.entry.is_dir:
                    return tr("Folder")
                ext = getattr(node.entry, "ext", os.path.splitext(node.entry.name)[1].lstrip("."))
                return ext if ext else tr("File")

        elif role == Qt.ItemDataRole.DecorationRole and col == 0:
            return self._icon_for(node.entry)

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if col == 2:
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

        return None

    def _icon_for(self, entry: FileEntry) -> QIcon:
        """Return the (cached) icon for *entry*; providers are slow per paint."""
        if entry.path.startswith("vfs://"):
            key = "\0dir" if entry.is_dir else "\0file"
        else:
            key = entry.path
        icon = self._icon_cache.get(key)
        if icon is not None:
            self._icon_cache.move_to_end(key)
        else:
            if entry.path.startswith("vfs://"):
                icon = self.icon_provider.icon(
                    QFileIconProvider.IconType.Folder if entry.is_dir else QFileIconProvider.IconType.File
                )
            else:
                icon = self.icon_provider.icon(QFileInfo(entry.path))
            self._icon_cache[key] = icon
            if len(self._icon_cache) > _ICON_CACHE_MAX:
                self._icon_cache.popitem(last=False)
        return icon

    def hasChildren(self, parent: QModelIndex = _INVALID_INDEX) -> bool:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        if parent_node.fetched:
            return parent_node.child_count() > 0
        return parent_node.entry.is_dir

    def canFetchMore(self, parent: QModelIndex) -> bool:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.entry.is_dir and not parent_node.fetched and not parent_node.loading

    def fetchMore(self, parent: QModelIndex) -> None:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        if parent_node.fetched or parent_node.loading:
            return

        path, show_files = parent_node.entry.path, self.show_files
        call = BackgroundCall(lambda: _scan_entries(path, show_files))
        call.finished.connect(lambda entries, n=parent_node, c=call: self._on_fetch_finished(c, n, entries))
        done, entries = call.start(_FETCH_GRACE_MS)
        if done:
            self._insert_children(parent, parent_node, entries or [])
        else:
            parent_node.loading = True
            self._pending_fetches.add(call)

    def _on_fetch_finished(self, call: BackgroundCall, node: TreeNode, entries: object) -> None:
        self._pending_fetches.discard(call)
        if not shiboken_is_valid(self):
            return  # model was replaced (e.g. "show files" toggled) mid-scan
        node.loading = False
        if not node.fetched:
            parent = QModelIndex() if node is self.root_node else self.createIndex(node.row(), 0, node)
            self._insert_children(parent, node, entries if isinstance(entries, list) else [])
        pending, self._pending_sync_path = self._pending_sync_path, None
        if pending is not None:
            self.path_ready.emit(pending)

    def _insert_children(self, parent: QModelIndex, node: TreeNode, entries: list[FileEntry]) -> None:
        """Insert scanned *entries* under *node*, sorted by the current sort settings."""
        entries = self._sort_entries(entries)
        if entries:
            self.beginInsertRows(parent, 0, len(entries) - 1)
            for row_idx, e in enumerate(entries):
                node.children.append(TreeNode(e, node, row_idx))
            self.endInsertRows()
        node.fetched = True
        node.loading = False
        if not entries and parent.isValid():
            # No rows were inserted, so views would keep showing an expand
            # arrow; a layout change makes them re-query hasChildren().
            self.layoutAboutToBeChanged.emit()
            self.layoutChanged.emit()

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self.sort_column = column
        self.sort_order = order
        
        self.layoutAboutToBeChanged.emit()
        
        # Save old persistent indexes and their target tree nodes before re-sorting
        old_persistent = self.persistentIndexList()
        persistent_nodes = [
            (idx, idx.internalPointer()) for idx in old_persistent if idx.isValid()
        ]
        
        self._sort_node_recursive(self.root_node)
        
        # Build list of updated persistent indexes
        from_indexes = []
        to_indexes = []
        for old_idx, node in persistent_nodes:
            from_indexes.append(old_idx)
            if node and node != self.root_node:
                to_indexes.append(self.createIndex(node.row(), old_idx.column(), node))
            else:
                to_indexes.append(QModelIndex())
                
        self.changePersistentIndexList(from_indexes, to_indexes)
        self.layoutChanged.emit()
        
    def _sort_node_recursive(self, node: TreeNode) -> None:
        if not node.fetched:
            return
            
        reverse = (self.sort_order == Qt.SortOrder.DescendingOrder)
        node.children.sort(key=lambda child: self._get_sort_key(child.entry), reverse=reverse)
        from atbcmder.core.config import Config
        folder_mode = Config().get("view", "sort_folder_mode", default="folders_first")
        if folder_mode == "files_first":
            node.children.sort(key=lambda child: child.entry.is_dir)
        elif folder_mode != "mixed":
            node.children.sort(key=lambda child: not child.entry.is_dir)
        
        for i, child in enumerate(node.children):
            child.row_index = i
            self._sort_node_recursive(child)



