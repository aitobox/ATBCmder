"""PathTree — a read-only folder tree built from a flat list of paths and sizes.

Folders are filled when they are expanded, so lists with 100,000 files open at once.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget

from atbcmder.core.i18n import tr

from .structured_panel import format_size
from .viewer_palette import ViewerPalette

#: Entries shown per folder; the rest is counted in one line.
MAX_CHILDREN = 5000


@dataclass
class Folder:
    """A folder with the total size and number of the files below it."""

    folders: dict[str, "Folder"] = field(default_factory=dict)
    files: list[tuple[str, int]] = field(default_factory=list)
    size: int = 0
    count: int = 0


def build_folders(paths: Iterable[tuple[tuple[str, ...], int]]) -> Folder:
    """Nest *paths* (parts and size); safe to run on a worker thread."""
    root = Folder()
    for parts, size in paths:
        node = root
        for part in parts[:-1]:
            node.size += size
            node.count += 1
            node = node.folders.setdefault(part, Folder())
        node.size += size
        node.count += 1
        node.files.append((parts[-1], size))
    return root


class _SizeItem(QTreeWidgetItem):
    """Sorts the size column by bytes instead of by text."""

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        tree = self.treeWidget()
        if tree is not None and tree.sortColumn() == 1:
            role = Qt.ItemDataRole.UserRole
            return (self.data(1, role) or 0) < (other.data(1, role) or 0)
        return self.text(0).casefold() < other.text(0).casefold()


class PathTree(QTreeWidget):
    """Name and size columns over nested folders."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setColumnCount(2)
        self.setUniformRowHeights(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._pending: dict[int, tuple[QTreeWidgetItem, Folder]] = {}
        self.itemExpanded.connect(self._fill_expanded)

    def set_root(self, root: Folder) -> None:
        """Show the content of *root*, built by :func:`build_folders`."""
        self.clear()
        self._pending.clear()
        self._fill(self.invisibleRootItem(), root)
        if self.topLevelItemCount() == 1:
            self.expandItem(self.topLevelItem(0))

    def _fill(self, parent: QTreeWidgetItem, folder: Folder) -> None:
        items: list[QTreeWidgetItem] = []
        for name, child in sorted(folder.folders.items(), key=lambda pair: pair[0].casefold())[:MAX_CHILDREN]:
            item = self._item(f"{name}/", child.size)
            item.setToolTip(0, f"{tr('Files')}: {child.count:,}")
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            self._pending[id(item)] = (item, child)
            items.append(item)
        room = MAX_CHILDREN - len(items)
        for name, size in sorted(folder.files, key=lambda pair: pair[0].casefold())[:room]:
            items.append(self._item(name, size))
        hidden = len(folder.folders) + len(folder.files) - len(items)
        if hidden > 0:
            items.append(QTreeWidgetItem([f"… +{hidden:,}", ""]))
        parent.addChildren(items)

    @staticmethod
    def _item(name: str, size: int) -> QTreeWidgetItem:
        item = _SizeItem([name, format_size(size)])
        item.setData(1, Qt.ItemDataRole.UserRole, size)
        item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return item

    def _fill_expanded(self, item: QTreeWidgetItem) -> None:
        pending = self._pending.pop(id(item), None)
        if pending is not None:
            self._fill(item, pending[1])

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.setStyleSheet(
            f"QTreeWidget {{ background: {pal.canvas_bg}; color: {pal.body_fg}; border: none; }}"
            f"QTreeWidget::item:selected {{ background: {pal.accent}; color: {pal.on_accent}; }}")

    def retranslate_ui(self) -> None:
        self.setHeaderLabels([tr("Name"), tr("Size")])
        self.setAccessibleName(tr("Files"))
