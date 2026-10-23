from __future__ import annotations
import os
import logging
import typing
from datetime import datetime
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt, QObject, QFileInfo
from PySide6.QtWidgets import QFileIconProvider
from atbcmder.core.i18n import tr
from .fs_model import FileEntry
from atbcmder.core.archive_drivers import get_driver

class TreeNode:
    __slots__ = ('entry', 'parent', 'children', 'fetched', 'row_index')

    def __init__(self, entry: FileEntry, parent: TreeNode | None = None, row_index: int = 0):
        self.entry = entry
        self.parent = parent
        self.children: list[TreeNode] = []
        self.fetched = False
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
    def __init__(self, root_path: str = "/", show_files: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.show_files = show_files
        self.icon_provider = QFileIconProvider()
        self.sort_column = 0
        self.sort_order = Qt.SortOrder.AscendingOrder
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
        entries = []
        try:
            if node.entry.path.startswith("vfs://"):
                # VFS browsing in the tree is not supported yet. Do NOT call
                # get_driver() here: it only understands archive suffixes and
                # raises ValueError for network VFS URLs (sftp://, ftp://, ...).
                pass
            else:
                for it in os.scandir(node.entry.path):
                    e = FileEntry(entry=it)
                    if self.show_files or e.is_dir:
                        entries.append(e)
        except OSError as e:
            logging.error(f"Failed to access directory {node.entry.path}: {e}")
            
        reverse = (self.sort_order == Qt.SortOrder.DescendingOrder)
        entries.sort(key=self._get_sort_key, reverse=reverse)
        from atbcmder.core.config import Config
        folder_mode = Config().get("view", "sort_folder_mode", default="folders_first")
        if folder_mode == "files_first":
            entries.sort(key=lambda x: x.is_dir)
        elif folder_mode != "mixed":
            entries.sort(key=lambda x: not x.is_dir)
        return entries

    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if not self.hasIndex(row, column, parent): return QModelIndex()
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        child_node = parent_node.child(row)
        if child_node:
            return self.createIndex(row, column, child_node)
        return QModelIndex()

    def index_from_path(self, path: str) -> QModelIndex:
        import os
        from pathlib import Path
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
            self.fetchMore(current_idx)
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

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.child_count()

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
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
            if not node.entry.path.startswith("vfs://"):
                file_info = QFileInfo(node.entry.path)
                return self.icon_provider.icon(file_info)
            else:
                return self.icon_provider.icon(
                    QFileIconProvider.IconType.Folder if node.entry.is_dir else QFileIconProvider.IconType.File
                )

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if col == 2:
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

        return None

    def hasChildren(self, parent: QModelIndex = QModelIndex()) -> bool:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        if parent_node.fetched:
            return parent_node.child_count() > 0
        return parent_node.entry.is_dir

    def canFetchMore(self, parent: QModelIndex) -> bool:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.entry.is_dir and not parent_node.fetched

    def fetchMore(self, parent: QModelIndex) -> None:
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        if parent_node.fetched: return
        
        entries = self._fetch_children(parent_node)
        if entries:
            self.beginInsertRows(parent, 0, len(entries) - 1)
            for row_idx, e in enumerate(entries):
                parent_node.children.append(TreeNode(e, parent_node, row_idx))
            self.endInsertRows()
            
        parent_node.fetched = True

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



