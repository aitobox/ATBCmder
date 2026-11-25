from PySide6.QtWidgets import QTreeView, QMenu, QWidget, QAbstractItemView, QHeaderView
from PySide6.QtCore import Signal, Qt, QPoint, QModelIndex, QAbstractItemModel
from PySide6.QtGui import QAction
from typing import Optional
from ..core.tree_model import DirTreeModel
from ..core.i18n import tr

class DirTreeView(QTreeView):
    path_selected = Signal(str)

    def __init__(self, root_path: str = "/", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        # UI & Header Configuration
        self.setSortingEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setUniformRowHeights(True)

        header = self.header()
        header.setSectionsClickable(True)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        self.tree_model = DirTreeModel(root_path=root_path, show_files=False, parent=self)
        self.tree_model.path_ready.connect(self.sync_to_path)
        self.setModel(self.tree_model)
        self.clicked.connect(self._on_clicked)

    def setModel(self, model: QAbstractItemModel | None) -> None:
        super().setModel(model)
        if model:
            self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            self.setColumnWidth(0, 250)  # Name (will stretch)
            self.setColumnWidth(1, 150)  # Date
            self.setColumnWidth(2, 100)  # Size
            self.setColumnWidth(3, 100)  # Type
            
            # Hide columns other than Name as requested
            self.setColumnHidden(1, True)
            self.setColumnHidden(2, True)
            self.setColumnHidden(3, True)

    def _create_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        act = QAction(tr("Show Files"), menu, checkable=True)
        act.setChecked(self.tree_model.show_files)
        act.triggered.connect(self._toggle_show_files)
        menu.addAction(act)
        return menu

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = self._create_context_menu()
        menu.exec(self.viewport().mapToGlobal(pos))

    def _toggle_show_files(self, checked: bool) -> None:
        root = self.tree_model.root_entry.path
        old_model = self.tree_model
        self.tree_model = DirTreeModel(root_path=root, show_files=checked, parent=self)
        self.tree_model.path_ready.connect(self.sync_to_path)
        self.setModel(self.tree_model)
        if old_model is not None:
            old_model.deleteLater()

    def _on_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        node = index.internalPointer()
        if node is not None and getattr(node, "entry", None) is not None:
            self.path_selected.emit(node.entry.path)

    def sync_to_path(self, path: str) -> None:
        idx = self.tree_model.index_from_path(path)
        if idx.isValid():
            self.setCurrentIndex(idx)
            self.scrollTo(idx)

