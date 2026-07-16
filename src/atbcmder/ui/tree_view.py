from PySide6.QtWidgets import QTreeView, QMenu, QWidget
from PySide6.QtCore import Signal, Qt, QPoint, QModelIndex
from PySide6.QtGui import QAction
from typing import Optional
from ..core.tree_model import DirTreeModel
from ..core.i18n import tr

class DirTreeView(QTreeView):
    path_selected = Signal(str)

    def __init__(self, root_path: str = "/", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        
        self.tree_model = DirTreeModel(root_path=root_path, show_files=False, parent=self)
        self.setModel(self.tree_model)
        self.clicked.connect(self._on_clicked)

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        act = QAction(tr("Show Files"), menu, checkable=True)
        act.setChecked(self.tree_model.show_files)
        act.triggered.connect(self._toggle_show_files)
        menu.addAction(act)
        menu.exec(self.mapToGlobal(pos))

    def _toggle_show_files(self, checked: bool) -> None:
        root = self.tree_model.root_entry.path
        old_model = self.tree_model
        self.tree_model = DirTreeModel(root_path=root, show_files=checked, parent=self)
        self.setModel(self.tree_model)
        if old_model is not None:
            old_model.deleteLater()

    def _on_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        node = index.internalPointer()
        self.path_selected.emit(node.entry.path)

    def sync_to_path(self, path: str) -> None:
        idx = self.tree_model.index_from_path(path)
        if idx.isValid():
            self.setCurrentIndex(idx)
            self.scrollTo(idx)
