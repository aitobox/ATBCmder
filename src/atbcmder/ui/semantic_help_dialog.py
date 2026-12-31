from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import tr
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogHeaderBar, make_hairline_divider


class SemanticHelpDialog(QDialog):
    def __init__(
        self,
        entries: list[tuple[str, str]],
        parent: QWidget | None = None,
        *,
        title: str | None = None,
        detail_header: str | None = None,
        filter_enabled: bool = False,
        sortable: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title or tr("Semantic Command Help"))
        self.setModal(True)
        self.resize(760, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            title or tr("Semantic Command Help"),
            symbol_name="search",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        self.search_edit: QLineEdit | None = None
        if filter_enabled:
            self.search_edit = QLineEdit(self)
            self.search_edit.setPlaceholderText(tr("Filter commands..."))
            self.search_edit.setClearButtonEnabled(True)
            self.search_edit.textChanged.connect(self._filter_entries)
            layout.addWidget(self.search_edit)

        self.command_tree = QTreeWidget(self)
        self.command_tree.setColumnCount(2)
        self.command_tree.setHeaderLabels([
            tr("Command"), detail_header or tr("Description"),
        ])
        self.command_tree.setRootIsDecorated(False)
        self.command_tree.setAlternatingRowColors(True)
        self.command_tree.setSelectionBehavior(
            QTreeWidget.SelectionBehavior.SelectRows
        )
        self.command_tree.setSelectionMode(
            QTreeWidget.SelectionMode.SingleSelection
        )
        self.command_tree.setUniformRowHeights(True)
        for command, summary in entries:
            item = QTreeWidgetItem([command, summary])
            item.setData(0, Qt.ItemDataRole.UserRole, command)
            self.command_tree.addTopLevelItem(item)
        self.command_tree.header().resizeSection(0, 470)
        self.command_tree.header().setStretchLastSection(True)
        self.command_tree.setSortingEnabled(sortable)
        if sortable:
            self.command_tree.sortItems(1, Qt.SortOrder.DescendingOrder)
        if self.command_tree.topLevelItemCount():
            self.command_tree.setCurrentItem(self.command_tree.topLevelItem(0))
        self.command_tree.itemActivated.connect(self._accept_item)
        self.command_tree.itemDoubleClicked.connect(self._accept_item)
        layout.addWidget(self.command_tree)
        layout.addWidget(make_hairline_divider(self))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self._accept_current)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.command_tree.setFocus()

    def selected_command(self) -> str:
        item = self.command_tree.currentItem()
        if item is None or item.isHidden():
            return ""
        return str(item.data(0, Qt.ItemDataRole.UserRole))

    def _filter_entries(self, text: str) -> None:
        needle = text.casefold().strip()
        first_visible: QTreeWidgetItem | None = None
        for index in range(self.command_tree.topLevelItemCount()):
            item = self.command_tree.topLevelItem(index)
            matches = not needle or any(
                needle in item.text(column).casefold() for column in range(2)
            )
            item.setHidden(not matches)
            if matches and first_visible is None:
                first_visible = item
        current = self.command_tree.currentItem()
        if current is None or current.isHidden():
            self.command_tree.setCurrentItem(first_visible)

    def _accept_current(self) -> None:
        if self.selected_command():
            self.accept()

    def _accept_item(self, item: QTreeWidgetItem, _column: int) -> None:
        self.command_tree.setCurrentItem(item)
        self._accept_current()
