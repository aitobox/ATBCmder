"""Sidebar page with attachments, annotations and form fields of a PDF file."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import space

from .panel_job import JobContext, PanelJobSlot
from .pdf_details import PACKAGE, PdfDetails, is_available, read_attachment, read_details, safe_name
from .structured_panel import format_size

_PAGE, _FILE = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1


class PdfDetailsView(QWidget):
    """Reads the details when it is first shown for a document."""

    page_requested = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xs"))
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.message, 1)
        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.tree, 1)
        self.save_btn = QPushButton(self)
        layout.addWidget(self.save_btn)
        self.tree.itemClicked.connect(self._on_clicked)
        self.tree.itemSelectionChanged.connect(self._update_button)
        self.tree.customContextMenuRequested.connect(self._show_menu)
        self.save_btn.clicked.connect(self.save_selected)
        self.details: Optional[PdfDetails] = None
        self._filepath = ""
        self._password = ""
        self._failed = False
        self._job = PanelJobSlot(self)
        self._save_job = PanelJobSlot(self)
        self.retranslate_ui()

    @property
    def is_running(self) -> bool:
        return self._job.is_running or self._save_job.is_running

    def set_document(self, filepath: str, password: str = "") -> None:
        """Show another file; nothing is read before the page is visible."""
        self._job.cancel()
        self._save_job.cancel()
        self._filepath, self._password = filepath, password
        self.details, self._failed = None, False
        self._show_details()
        if self.isVisible():
            self._read()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._read()

    def _read(self) -> None:
        if not self._filepath or self.details is not None or self._failed or self._job.is_running:
            return
        if not is_available():
            self._show_details()
            return
        path, password = self._filepath, self._password

        def read(context: JobContext) -> PdfDetails:
            return read_details(path, password, context.check)

        self._job.start(read, on_done=self._on_read, on_error=self._on_failed)
        self._show_details()

    def _on_read(self, details: PdfDetails) -> None:
        self.details = details
        self._show_details()

    def _on_failed(self, _error: Exception) -> None:
        self._failed = True
        self._show_details()

    def _show_details(self) -> None:
        details = self.details
        self.tree.clear()
        self.tree.setVisible(bool(details))
        self.message.setVisible(not details)
        self._update_button()
        if not details:
            if not is_available():
                text = safe_tr("This needs the optional Python package '%s'.", PACKAGE)
            elif self._failed:
                text = tr("Failed")
            else:
                text = tr("No Data") if details is not None else tr("Loading…") if self._filepath else ""
            self.message.setText(text)
            return
        group = self._group(tr("Attachments"), len(details.attachments))
        for index, item in enumerate(details.attachments):
            size = format_size(item.size) if item.size is not None else ""
            self._add(group, item.name, size, _FILE, index)
        group = self._group(tr("Annotations"), len(details.annotations))
        for note in details.annotations:
            text = ": ".join(part for part in (note.author, note.text) if part) or note.kind
            self._add(group, f"{note.page + 1}  {note.kind}", text, _PAGE, note.page)
        group = self._group(tr("Form Fields"), len(details.fields))
        for entry in details.fields:
            self._add(group, entry.name, entry.value)

    def _group(self, title: str, count: int) -> Optional[QTreeWidgetItem]:
        if not count:
            return None
        group = QTreeWidgetItem(self.tree, [f"{title} ({count})"])
        group.setFirstColumnSpanned(True)
        group.setFlags(Qt.ItemFlag.ItemIsEnabled)
        group.setExpanded(True)
        return group

    @staticmethod
    def _add(group: Optional[QTreeWidgetItem], name: str, text: str, role: int = 0, value: int = 0) -> None:
        item = QTreeWidgetItem([name, " ".join(text.split())])
        if group is not None:
            group.addChild(item)
        item.setToolTip(0, name)
        item.setToolTip(1, text)
        if role:
            item.setData(0, role, value)

    # -- actions -----------------------------------------------------------

    def _on_clicked(self, item: QTreeWidgetItem) -> None:
        page = item.data(0, _PAGE)
        if isinstance(page, int):
            self.page_requested.emit(page)

    def _selected_file(self) -> Optional[int]:
        items = self.tree.selectedItems()
        index = items[0].data(0, _FILE) if items else None
        return index if isinstance(index, int) else None

    def _update_button(self) -> None:
        self.save_btn.setVisible(bool(self.details and self.details.attachments))
        self.save_btn.setEnabled(self._selected_file() is not None)

    def _show_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        if item is None or item.parent() is None:
            return
        from PySide6.QtGui import QGuiApplication

        menu = QMenu(self)
        text = item.toolTip(1) or item.toolTip(0)
        menu.addAction(tr("Copy"), lambda: QGuiApplication.clipboard().setText(text))
        if item.data(0, _FILE) is not None:
            menu.addAction(tr("Extract"), self.save_selected)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def save_selected(self) -> None:
        """Ask where to put the selected attachment and write it there."""
        index = self._selected_file()
        if index is None or self.details is None:
            return
        name = safe_name(self.details.attachments[index].name)
        target, _ = QFileDialog.getSaveFileName(self, tr("Extract"), name)
        if not target:
            return
        path, password = self._filepath, self._password

        def save(context: JobContext) -> None:
            data = read_attachment(path, index, password, context.check)
            context.check()
            with open(target, "wb") as stream:
                stream.write(data)

        self._save_job.start(save, on_done=lambda _none: None, on_error=lambda _error: self._show_save_error())

    def _show_save_error(self) -> None:
        self.message.setText(tr("Failed"))
        self.message.show()

    def retranslate_ui(self) -> None:
        self.save_btn.setText(tr("Extract"))
        self._show_details()
