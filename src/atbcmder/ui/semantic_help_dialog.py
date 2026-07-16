from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import tr


class SemanticHelpDialog(QDialog):
    def __init__(
        self,
        entries: list[tuple[str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Semantic Command Help"))
        self.setModal(True)
        self.resize(760, 460)

        layout = QVBoxLayout(self)
        self.command_tree = QTreeWidget(self)
        self.command_tree.setColumnCount(2)
        self.command_tree.setHeaderLabels([tr("Command"), tr("Description")])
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
        if self.command_tree.topLevelItemCount():
            self.command_tree.setCurrentItem(self.command_tree.topLevelItem(0))
        self.command_tree.header().resizeSection(0, 470)
        self.command_tree.header().setStretchLastSection(True)
        self.command_tree.itemActivated.connect(self._accept_item)
        self.command_tree.itemDoubleClicked.connect(self._accept_item)
        layout.addWidget(self.command_tree)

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
        return str(item.data(0, Qt.ItemDataRole.UserRole)) if item else ""

    def _accept_current(self) -> None:
        if self.selected_command():
            self.accept()

    def _accept_item(self, item: QTreeWidgetItem, _column: int) -> None:
        self.command_tree.setCurrentItem(item)
        self._accept_current()
