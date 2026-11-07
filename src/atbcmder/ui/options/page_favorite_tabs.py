from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QPushButton, QInputDialog, QMessageBox, QAbstractItemView
)
from PySide6.QtCore import Qt

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.favorite_tabs import FavoriteTabsManager, FavoriteTabSet

class FavoriteTabsPage(BaseOptionsPage):
    """Configuration page for managing Favorite Tab sets."""

    page_title = "Favorite Tabs"
    page_category = "Folder tabs"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager = FavoriteTabsManager()
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)

        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._tree.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self._tree, stretch=7)

        btn_layout = QVBoxLayout()
        self._btn_rename = QPushButton()
        self._btn_rename.clicked.connect(self._on_rename)
        self._btn_add = QPushButton()
        self._btn_add.clicked.connect(self._on_add)
        self._btn_delete = QPushButton()
        self._btn_delete.clicked.connect(self._on_delete)
        self._btn_sort = QPushButton()
        self._btn_sort.clicked.connect(self._on_sort)

        btn_layout.addWidget(self._btn_rename)
        btn_layout.addWidget(self._btn_add)
        btn_layout.addWidget(self._btn_delete)
        btn_layout.addWidget(self._btn_sort)
        btn_layout.addStretch()

        layout.addLayout(btn_layout, stretch=3)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._btn_rename.setText(tr("Rename"))
        self._btn_add.setText(tr("Add..."))
        self._btn_delete.setText(tr("Delete..."))
        self._btn_sort.setText(tr("Sort..."))
        for i in range(self._tree.topLevelItemCount()):
            top = self._tree.topLevelItem(i)
            for j in range(top.childCount()):
                child = top.child(j)
                data = child.data(0, Qt.ItemDataRole.UserRole)
                if data:
                    side, tab = data
                    prefix = tr("Left") if side == "left" else tr("Right")
                    child.setText(0, safe_tr("%s: %s (%s)", prefix, tab.path, tab.lock_mode))

    def load_settings(self) -> None:
        self._tree.clear()
        for fav_set in self._manager.list_sets():
            self._add_set_to_tree(fav_set)
        self.mark_clean()
        self._update_buttons()

    def save_settings(self) -> None:
        if not self.is_dirty():
            return
        
        # Save order from tree
        ordered_names = []
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            ordered_names.append(item.text(0))
            
        self._manager.reorder_sets(ordered_names)
        self.mark_clean()

    def _add_set_to_tree(self, fav_set: FavoriteTabSet) -> None:
        top = QTreeWidgetItem(self._tree, [fav_set.name])
        top.setFlags(top.flags() | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        
        for tab in fav_set.left_tabs:
            child = QTreeWidgetItem(top, [safe_tr("%s: %s (%s)", tr("Left"), tab.path, tab.lock_mode)])
            child.setData(0, Qt.ItemDataRole.UserRole, ("left", tab))
            child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsDragEnabled & ~Qt.ItemFlag.ItemIsDropEnabled)
            
        for tab in fav_set.right_tabs:
            child = QTreeWidgetItem(top, [safe_tr("%s: %s (%s)", tr("Right"), tab.path, tab.lock_mode)])
            child.setData(0, Qt.ItemDataRole.UserRole, ("right", tab))
            child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsDragEnabled & ~Qt.ItemFlag.ItemIsDropEnabled)

    def _update_buttons(self) -> None:
        selected = self._tree.selectedItems()
        has_sel = len(selected) > 0 and selected[0].parent() is None
        self._btn_rename.setEnabled(has_sel)
        self._btn_delete.setEnabled(has_sel)

    def _on_rename(self) -> None:
        selected = self._tree.selectedItems()
        if not selected or selected[0].parent() is not None:
            return

        item = selected[0]
        old_name = item.text(0)
        new_name, ok = QInputDialog.getText(self, tr("Rename"), tr("New name:"), text=old_name)
        if ok and new_name and new_name != old_name:
            new_name = new_name.strip()
            if not new_name:
                return
            if self._manager.rename_set(old_name, new_name):
                item.setText(0, new_name)
                # Issue #6: keep last_loaded in sync
                from atbcmder.core.fav_tab_config import FavTabConfig
                cfg = FavTabConfig()
                if cfg.get_last_loaded() == old_name:
                    cfg.set_last_loaded(new_name)
                    cfg.save()
                self.mark_dirty()
            else:
                QMessageBox.warning(self, tr("Error"), tr("Name already exists or invalid."))

    def _on_add(self) -> None:
        # Ask main window to do the save logic, then reload our tree
        if self.window() and hasattr(self.window(), "cmd_SaveFavoriteTabs"):
            self.window().cmd_SaveFavoriteTabs()
            self.load_settings()

    def _on_delete(self) -> None:
        selected = self._tree.selectedItems()
        if not selected or selected[0].parent() is not None:
            return
            
        item = selected[0]
        name = item.text(0)
        ans = QMessageBox.question(self, tr("Confirm"), safe_tr("Delete favorite tab set '%s'?", name))
        if ans == QMessageBox.StandardButton.Yes:
            self._manager.remove_set(name)
            self._tree.takeTopLevelItem(self._tree.indexOfTopLevelItem(item))
            # Issue #6: clear last_loaded if we just deleted the active set
            from atbcmder.core.fav_tab_config import FavTabConfig
            cfg = FavTabConfig()
            if cfg.get_last_loaded() == name:
                cfg.set_last_loaded("")
                cfg.save()
            self.mark_dirty()

    def _on_sort(self) -> None:
        self._tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.mark_dirty()
