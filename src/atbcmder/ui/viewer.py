"""
WARNING: This file is DEPRECATED. Use UniversalViewerDialog instead.

Read-only text file viewer — non-modal, multiple instances allowed.
"""
from __future__ import annotations
import warnings

import os
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
    QPushButton, QLabel, QLineEdit, QMessageBox, QCheckBox
)

from ..core.i18n import on_language_changed, safe_tr, tr
from .highlighter import CodeHighlighter


class ViewerDialog(QMainWindow):
    """Non-modal text viewer window (used for log files and similar plain text)."""

    closed = Signal()
    MAX_TEXT_SIZE = 5 * 1024 * 1024
    MAX_HEX_SIZE = 1 * 1024 * 1024

    def __init__(self, filepath: str, parent=None) -> None:
        warnings.warn("ViewerDialog is deprecated, use UniversalViewerDialog", DeprecationWarning, stacklevel=2)
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.filepath = filepath
        self.setWindowTitle(safe_tr("View - %s", os.path.basename(filepath)))
        self.resize(700, 500)

        central = QWidget(self)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # Search panel
        search_layout = QHBoxLayout()
        self.search_input = QLineEdit(central)
        self.search_input.setPlaceholderText(tr("Find text..."))
        self.search_input.returnPressed.connect(self._find_text)

        self.find_btn = QPushButton(tr("Find Next"), central)
        self.find_btn.clicked.connect(self._find_text)

        self.hex_toggle = QCheckBox(tr("Hex View"), central)
        self.hex_toggle.toggled.connect(self._toggle_hex_view)

        self.search_label = QLabel(tr("Search:"), central)
        search_layout.addWidget(self.search_label)
        search_layout.addWidget(self.search_input)
        search_layout.addWidget(self.find_btn)
        search_layout.addWidget(self.hex_toggle)
        search_layout.addStretch()

        # Text view
        self.text_edit = QPlainTextEdit(central)
        self.text_edit.setReadOnly(True)
        from ..core.config import Config
        from PySide6.QtGui import QFont
        cfg = Config()
        font_name = cfg.get("viewer", "font_name", default="Menlo")
        font_size = int(cfg.get("viewer", "font_size", default=14))
        wrap = bool(cfg.get("viewer", "wrap_text", default=False))
        tab_size = int(cfg.get("viewer", "tab_size", default=8))
        font = QFont(font_name)
        font.setPointSize(font_size)
        self.text_edit.setFont(font)
        self.text_edit.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if wrap else QPlainTextEdit.LineWrapMode.NoWrap
        )
        char_w = self.text_edit.fontMetrics().horizontalAdvance(' ')
        if char_w > 0:
            self.text_edit.setTabStopDistance(tab_size * char_w)
        self.highlighter = CodeHighlighter(self.text_edit.document())

        layout.addLayout(search_layout)
        layout.addWidget(self.text_edit)

        self._load_file()
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
        else:
            super().keyPressEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(safe_tr("View - %s", os.path.basename(self.filepath)))
        self.search_input.setPlaceholderText(tr("Find text..."))
        self.find_btn.setText(tr("Find Next"))
        self.hex_toggle.setText(tr("Hex View"))
        self.search_label.setText(tr("Search:"))

    def _toggle_hex_view(self, checked: bool) -> None:
        self._load_file(hex_mode=checked)

    def _load_file(self, hex_mode: bool = False) -> None:
        try:
            if hex_mode:
                with open(self.filepath, "rb") as f:
                    content_bytes = f.read(self.MAX_HEX_SIZE + 1)
                truncated = len(content_bytes) > self.MAX_HEX_SIZE
                if truncated:
                    content_bytes = content_bytes[:self.MAX_HEX_SIZE]

                # Format as hex dump
                lines = []
                for i in range(0, len(content_bytes), 16):
                    chunk = content_bytes[i:i+16]
                    hex_str = " ".join(f"{b:02x}" for b in chunk)
                    ascii_str = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
                    lines.append(f"{i:08x}  {hex_str:<47}  {ascii_str}")
                if truncated:
                    lines.append("")
                    lines.append(tr("Preview truncated (file exceeds size limit)."))
                self.text_edit.setPlainText("\n".join(lines))
            else:
                from ..utils.encoding_utils import detect_text_encoding
                with open(self.filepath, "rb") as f:
                    raw = f.read(self.MAX_TEXT_SIZE + 1)
                truncated = len(raw) > self.MAX_TEXT_SIZE
                if truncated:
                    raw = raw[:self.MAX_TEXT_SIZE]
                codec, _ = detect_text_encoding(raw)
                content = raw.decode(codec, errors="replace")
                if truncated:
                    content += "\n\n" + tr("Preview truncated (file exceeds size limit).")
                self.text_edit.setPlainText(content)
        except OSError as e:
            QMessageBox.critical(self, tr("Error"), safe_tr("Could not load file:\n%s", str(e)))
            self.close()

    def _find_text(self) -> None:
        text = self.search_input.text()
        if not text:
            return

        # Move cursor to find next occurrence
        found = self.text_edit.find(text)
        if not found:
            # Wrap around search from beginning
            cursor = self.text_edit.textCursor()
            cursor.movePosition(cursor.MoveOperation.Start)
            self.text_edit.setTextCursor(cursor)
            found = self.text_edit.find(text)
            if not found:
                QMessageBox.information(self, tr("Search"), safe_tr("Text '%s' not found.", text))

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if event.isAccepted():
            unsub = getattr(self, "_unsubscribe_i18n", None)
            if callable(unsub):
                unsub()
                self._unsubscribe_i18n = None
            self.closed.emit()