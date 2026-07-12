from __future__ import annotations
import os
import logging
import typing
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt, QObject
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
        self.root_entry = FileEntry(filepath=root_path, display_name=os.path.basename(root_path) or "/")
        self.root_node = TreeNode(self.root_entry)
        
        entries = self._fetch_children(self.root_node)
        for row_idx, e in enumerate(entries):
            self.root_node.children.append(TreeNode(e, self.root_node, row_idx))
        self.root_node.fetched = True

    def _fetch_children(self, node: TreeNode) -> list[FileEntry]:
        entries = []
        try:
            if node.entry.path.startswith("vfs://"):
                _ = get_driver(node.entry.path)
                pass # VFS logic to be added later if needed, stub for now
            else:
                for it in os.scandir(node.entry.path):
                    e = FileEntry(entry=it)
                    if self.show_files or e.is_dir:
                        entries.append(e)
        except OSError as e:
            logging.error(f"Failed to access directory {node.entry.path}: {e}")
            
        entries.sort(key=lambda x: (not x.is_dir, x.name.lower()))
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
        return 1

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> typing.Any:
        if not index.isValid(): return None
        node = index.internalPointer()
        if role == Qt.ItemDataRole.DisplayRole:
            return node.entry.name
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
