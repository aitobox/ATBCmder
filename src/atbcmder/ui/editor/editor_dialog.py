"""
Text editor dialog (F4) for creating and editing files (Legacy / Dialog fallback).
"""
from __future__ import annotations

import os
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
    QPushButton, QLabel, QLineEdit, QMessageBox, QDialogButtonBox, QWidget
)

from ...core.i18n import tr
from ..highlighter import CodeHighlighter


class EditorDialog(QDialog):
    def __init__(self, filepath: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath = filepath
        self._is_dirty = False
        self._is_loading = False
        self.setWindowTitle(tr("Edit - %s") % os.path.basename(filepath))
        self.resize(700, 500)
        
        layout = QVBoxLayout(self)
        
        # Action bar
        actions_layout = QHBoxLayout()
        self.save_btn = QPushButton(tr("Save"), self)
        self.save_btn.clicked.connect(self._save_file)
        
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(tr("Find text..."))
        self.search_input.returnPressed.connect(self._find_text)
        
        self.find_btn = QPushButton(tr("Find Next"), self)
        self.find_btn.clicked.connect(self._find_text)
        
        self.label_search = QLabel(tr("Search:"), self)
        actions_layout.addWidget(self.save_btn)
        actions_layout.addWidget(self.label_search)
        actions_layout.addWidget(self.search_input)
        actions_layout.addWidget(self.find_btn)
        actions_layout.addStretch()
        
        # Text edit
        self.text_edit = QPlainTextEdit(self)
        self.text_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text_edit.textChanged.connect(self._on_text_changed)
        self.highlighter = CodeHighlighter(self.text_edit.document())
        
        layout.addLayout(actions_layout)
        layout.addWidget(self.text_edit)
        
        # Dialog buttons (Save/Close)
        self.btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close,
            self
        )
        self.btn_box.rejected.connect(self.close)
        layout.addWidget(self.btn_box)
        
        self._load_file()

    def _load_file(self) -> None:
        self._is_loading = True
        try:
            if not os.path.exists(self.filepath):
                # New file
                self.text_edit.setPlainText("")
                self._is_dirty = False
                return
                
            try:
                with open(self.filepath, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                self.text_edit.setPlainText(content)
                self._is_dirty = False
            except OSError as e:
                QMessageBox.critical(self, tr("Error"), tr("Could not load file:\n%s") % e)
                self.reject()
        finally:
            self._is_loading = False

    def _save_file(self) -> None:
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                f.write(self.text_edit.toPlainText())
            self._is_dirty = False
            self.save_btn.setStyleSheet("")
            self.setWindowTitle(tr("Edit - %s") % os.path.basename(self.filepath))
        except OSError as e:
            QMessageBox.critical(self, tr("Error"), tr("Could not save file:\n%s") % e)

    def _on_text_changed(self) -> None:
        if self._is_loading:
            return
        if not self._is_dirty:
            self._is_dirty = True
            self.save_btn.setStyleSheet("QPushButton { font-weight: bold; color: red; }")
            self.setWindowTitle(tr("Edit - %s*") % os.path.basename(self.filepath))

    def _find_text(self) -> None:
        text = self.search_input.text()
        if not text:
            return
        found = self.text_edit.find(text)
        if not found:
            cursor = self.text_edit.textCursor()
            cursor.movePosition(cursor.MoveOperation.Start)
            self.text_edit.setTextCursor(cursor)
            found = self.text_edit.find(text)
            if not found:
                QMessageBox.information(self, tr("Search"), tr("Text '%s' not found.") % text)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._is_dirty:
            res = QMessageBox.warning(
                self,
                tr("Unsaved Changes"),
                tr("You have unsaved changes. Do you want to save them before closing?"),
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save
            )
            if res == QMessageBox.StandardButton.Save:
                self._save_file()
                if self._is_dirty:  # Save failed
                    event.ignore()
                else:
                    event.accept()
            elif res == QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()

    def retranslate_ui(self) -> None:
        base = os.path.basename(self.filepath)
        if self._is_dirty:
            self.setWindowTitle(tr("Edit - %s*") % base)
        else:
            self.setWindowTitle(tr("Edit - %s") % base)
        self.save_btn.setText(tr("Save"))
        self.search_input.setPlaceholderText(tr("Find text..."))
        self.find_btn.setText(tr("Find Next"))
        self.label_search.setText(tr("Search:"))
