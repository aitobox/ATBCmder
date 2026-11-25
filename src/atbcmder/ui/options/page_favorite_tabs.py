from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QPushButton, QInputDialog, QMessageBox, QAbstractItemView, QLabel
)
from PySide6.QtCore import QEvent, QObject, Qt

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.favorite_tabs import FavoriteTabsManager, FavoriteTabSet

# Top-level items hold the staged set and the name it had on disk (None if new).
_SET_ROLE = Qt.ItemDataRole.UserRole
_ORIGINAL_NAME_ROLE = Qt.ItemDataRole.UserRole + 1

class FavoriteTabsPage(BaseOptionsPage):
    """Configuration page for managing Favorite Tab sets."""

    page_title = "Favorite Tabs"
    page_category = "Folder tabs"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._manager = FavoriteTabsManager()
        self._loading = False
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)

        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._tree.itemSelectionChanged.connect(self._update_buttons)
        self._empty_hint_label = QLabel(self._tree.viewport())
        self._empty_hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint_label.setWordWrap(True)
        self._empty_hint_label.setStyleSheet("color: palette(placeholder-text);")
        self._empty_hint_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._empty_hint_label.hide()
        self._tree.viewport().installEventFilter(self)
        tree_model = self._tree.model()
        tree_model.rowsInserted.connect(self._on_rows_changed)
        tree_model.rowsRemoved.connect(self._on_rows_changed)
        tree_model.rowsMoved.connect(self._on_rows_changed)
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
        self._empty_hint_label.setText(tr("No saved tab sets found."))
        for i in range(self._tree.topLevelItemCount()):
            top = self._tree.topLevelItem(i)
            for j in range(top.childCount()):
                child = top.child(j)
                data = child.data(0, Qt.ItemDataRole.UserRole)
                if data:
                    side, tab = data
                    prefix = tr("Left") if side == "left" else tr("Right")
                    child.setText(0, safe_tr("%s: %s (%s)", prefix, tab.path, tab.lock_mode))
        self._update_empty_hint()

    def _update_empty_hint(self) -> None:
        if self._tree.topLevelItemCount() == 0:
            self._empty_hint_label.setGeometry(self._tree.viewport().rect().adjusted(16, 16, -16, -16))
            self._empty_hint_label.show()
            self._empty_hint_label.raise_()
        else:
            self._empty_hint_label.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._tree.viewport() and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._update_empty_hint()
        return super().eventFilter(watched, event)

    def load_settings(self) -> None:
        self._loading = True
        try:
            self._tree.clear()
            for fav_set in self._manager.list_sets():
                self._add_set_to_tree(fav_set, original_name=fav_set.name)
        finally:
            self._loading = False
        self.mark_clean()
        self._update_buttons()

    def save_settings(self) -> None:
        """Write the staged sets (order, renames, deletions, additions) to disk."""
        if not self.is_dirty():
            return

        sets: list[FavoriteTabSet] = []
        renamed: dict[str, str] = {}
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            fav: FavoriteTabSet = item.data(0, _SET_ROLE)
            name = item.text(0)
            sets.append(FavoriteTabSet(name=name, left_tabs=fav.left_tabs, right_tabs=fav.right_tabs))
            original = item.data(0, _ORIGINAL_NAME_ROLE)
            if original:
                renamed[original] = name
        self._manager.save_sets(sets)

        # Issue #6: keep last_loaded pointing at the same set (or clear it).
        from atbcmder.core.fav_tab_config import FavTabConfig
        cfg = FavTabConfig()
        last = cfg.get_last_loaded()
        if last:
            new_last = renamed.get(last, "")
            if new_last != last:
                cfg.set_last_loaded(new_last)
                cfg.save()
        self.load_settings()

    def _staged_names(self, exclude: QTreeWidgetItem | None = None) -> set[str]:
        return {
            self._tree.topLevelItem(i).text(0)
            for i in range(self._tree.topLevelItemCount())
            if self._tree.topLevelItem(i) is not exclude
        }

    def _main_window(self) -> QWidget | None:
        """The main window that hosts the options dialog, if any."""
        win = self.window()
        for candidate in (win, win.parentWidget() if win is not None else None):
            if candidate is not None and hasattr(candidate, "_capture_favorite_tabs"):
                return candidate
        return None

    def _on_rows_changed(self, *args) -> None:
        if not self._loading:
            self.mark_dirty()

    def _add_set_to_tree(self, fav_set: FavoriteTabSet, original_name: str | None = None,
                         index: int | None = None) -> QTreeWidgetItem:
        top = QTreeWidgetItem([fav_set.name])
        top.setData(0, _SET_ROLE, fav_set)
        top.setData(0, _ORIGINAL_NAME_ROLE, original_name)
        # Sets can be dragged between other sets, but never dropped *into* one
        # (that would make it a child and drop it on save).
        top.setFlags((top.flags() | Qt.ItemFlag.ItemIsDragEnabled) & ~Qt.ItemFlag.ItemIsDropEnabled)
        if index is None:
            self._tree.addTopLevelItem(top)
        else:
            self._tree.insertTopLevelItem(index, top)

        for tab in fav_set.left_tabs:
            child = QTreeWidgetItem(top, [safe_tr("%s: %s (%s)", tr("Left"), tab.path, tab.lock_mode)])
            child.setData(0, Qt.ItemDataRole.UserRole, ("left", tab))
            child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsDragEnabled & ~Qt.ItemFlag.ItemIsDropEnabled)

        for tab in fav_set.right_tabs:
            child = QTreeWidgetItem(top, [safe_tr("%s: %s (%s)", tr("Right"), tab.path, tab.lock_mode)])
            child.setData(0, Qt.ItemDataRole.UserRole, ("right", tab))
            child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsDragEnabled & ~Qt.ItemFlag.ItemIsDropEnabled)
        return top

    def _update_buttons(self) -> None:
        selected = self._tree.selectedItems()
        has_sel = len(selected) > 0 and selected[0].parent() is None
        self._btn_rename.setEnabled(has_sel)
        self._btn_delete.setEnabled(has_sel)
        self._btn_add.setEnabled(self._main_window() is not None)
        self._update_empty_hint()

    def showEvent(self, event) -> None:
        # The page is built before it is reparented into the dialog, so the
        # main window only becomes reachable once it is shown.
        super().showEvent(event)
        self._update_buttons()

    def _on_rename(self) -> None:
        selected = self._tree.selectedItems()
        if not selected or selected[0].parent() is not None:
            return

        item = selected[0]
        old_name = item.text(0)
        new_name, ok = QInputDialog.getText(self, tr("Rename"), tr("New name:"), text=old_name)
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return
        if new_name in self._staged_names(exclude=item):
            QMessageBox.warning(self, tr("Error"), tr("Name already exists or invalid."))
            return
        item.setText(0, new_name)
        self.mark_dirty()

    def _on_add(self) -> None:
        """Stage a new set captured from both panels' current tabs."""
        main_window = self._main_window()
        if main_window is None:
            return
        name, ok = QInputDialog.getText(self, tr("Save Favorite Tabs"), tr("Enter name for tab set:"))
        if not ok:
            return
        name = name.strip()
        if not name:
            return

        fav = main_window._capture_favorite_tabs(name)
        existing = next((self._tree.topLevelItem(i) for i in range(self._tree.topLevelItemCount())
                         if self._tree.topLevelItem(i).text(0) == name), None)
        if existing is not None:
            ans = QMessageBox.question(
                self,
                tr("Save Favorite Tabs"),
                safe_tr("A tab set named \"%s\" already exists. Overwrite?", name),
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            index = self._tree.indexOfTopLevelItem(existing)
            original = existing.data(0, _ORIGINAL_NAME_ROLE)
            self._tree.takeTopLevelItem(index)
            item = self._add_set_to_tree(fav, original_name=original, index=index)
        else:
            item = self._add_set_to_tree(fav)
        self._tree.setCurrentItem(item)
        self.mark_dirty()

    def _on_delete(self) -> None:
        selected = self._tree.selectedItems()
        if not selected or selected[0].parent() is not None:
            return

        item = selected[0]
        name = item.text(0)
        ans = QMessageBox.question(self, tr("Confirm"), safe_tr("Delete favorite tab set '%s'?", name))
        if ans == QMessageBox.StandardButton.Yes:
            self._tree.takeTopLevelItem(self._tree.indexOfTopLevelItem(item))
            self.mark_dirty()

    def _on_sort(self) -> None:
        self._tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.mark_dirty()
