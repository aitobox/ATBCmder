"""Directory playlist popup widget showing all video files in current folder with filtering."""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QLineEdit, QLabel, QPushButton, QWidget
)

from atbcmder.core.i18n import safe_tr, tr


class PlaylistPopup(QDialog):
    """Popup window listing sibling video files in the directory with search filter."""

    video_selected = Signal(str)

    def __init__(self, video_files: list[str], current_path: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.video_files = video_files
        self.current_path = os.path.abspath(current_path)

        self.setObjectName("PlaylistPopup")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Header
        header_row = QHBoxLayout()
        self.lbl_title = QLabel(safe_tr("Playlist (%d videos)", len(self.video_files)), self)
        self.lbl_title.setStyleSheet("font-weight: bold; color: #0F172A; font-size: 13px;")
        self.btn_close = QPushButton("✕", self)
        self.btn_close.setToolTip(tr("Close"))
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.setStyleSheet("padding: 0px; min-height: 0px;")
        self.btn_close.clicked.connect(self.close)
        header_row.addWidget(self.lbl_title)
        header_row.addStretch()
        header_row.addWidget(self.btn_close)
        layout.addLayout(header_row)

        # Filter box
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(tr("Filter videos..."))
        self.search_input.textChanged.connect(self._filter_items)
        layout.addWidget(self.search_input)

        # List
        self.list_widget = QListWidget(self)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget)

        self._populate_items()

    def retranslate_ui(self) -> None:
        """Update translated UI strings."""
        self.lbl_title.setText(safe_tr("Playlist (%d videos)", len(self.video_files)))
        self.btn_close.setToolTip(tr("Close"))
        self.search_input.setPlaceholderText(tr("Filter videos..."))

    def _populate_items(self, filter_text: str = "") -> None:
        self.list_widget.clear()
        filter_lower = filter_text.strip().lower()

        for fpath in self.video_files:
            fname = os.path.basename(fpath)
            if filter_lower and filter_lower not in fname.lower():
                continue
            item = QListWidgetItem(f"🎬  {fname}")
            item.setData(Qt.ItemDataRole.UserRole, fpath)
            if os.path.abspath(fpath) == self.current_path:
                item.setText(f"▶  {fname}")
                item.setSelected(True)
            self.list_widget.addItem(item)

        if self.list_widget.selectedItems():
            self.list_widget.scrollToItem(self.list_widget.selectedItems()[0])

    def _filter_items(self, text: str) -> None:
        self._populate_items(text)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        fpath = item.data(Qt.ItemDataRole.UserRole)
        if fpath:
            self.video_selected.emit(fpath)
            self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            selected = self.list_widget.selectedItems()
            if selected:
                self._on_item_double_clicked(selected[0])
                event.accept()
                return
        elif event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)
