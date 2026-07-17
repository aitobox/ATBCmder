"""Language/i18n options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QComboBox, QLabel,
                                QVBoxLayout, QGroupBox)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import list_available_languages, tr, detect_system_language


class LanguagePage(BaseOptionsPage):
    """Language selection options page."""

    page_title = "Language"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._group = QGroupBox()
        form = QFormLayout(self._group)

        self._lang_combo = QComboBox()
        self._lang_combo.currentIndexChanged.connect(self.mark_dirty)
        self._lang_combo.currentIndexChanged.connect(self._on_combo_changed)
        self._lang_label = QLabel()
        form.addRow(self._lang_label, self._lang_combo)

        self._lang_hint = QLabel()
        # Initial style will be set in _on_combo_changed
        form.addRow("", self._lang_hint)

        self._note = QLabel()
        self._note.setWordWrap(True)
        form.addRow(self._note)

        layout.addWidget(self._group)
        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._group.setTitle(tr("Language"))
        self._lang_label.setText(tr("Language:"))
        self._note.setText(tr("Changes apply immediately. Switch back anytime here."))

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        langs = list_available_languages()
        
        model = QStandardItemModel()
        
        # Add System Language
        sys_item = QStandardItem(tr("System Language"))
        sys_item.setData("auto", Qt.ItemDataRole.UserRole)
        model.appendRow(sys_item)
        
        # Add Separator
        sep_item = QStandardItem("─────")
        sep_item.setEnabled(False)
        sep_item.setSelectable(False)
        model.appendRow(sep_item)
        
        # Add actual languages
        for lang in langs:
            item = QStandardItem(lang)
            item.setData(lang, Qt.ItemDataRole.UserRole)
            model.appendRow(item)
            
        self._lang_combo.setModel(model)

        current = cfg.get("language", "po_file", default="auto")
        if current in ("auto", "", None):
            self._lang_combo.setCurrentIndex(0)
        else:
            idx = self._lang_combo.findData(current)
            if idx >= 0:
                self._lang_combo.setCurrentIndex(idx)

        self._on_combo_changed(self._lang_combo.currentIndex())
        self.mark_clean()

    def _on_combo_changed(self, index: int) -> None:
        data = self._lang_combo.itemData(index)
        if data == "auto":
            sys_lang = detect_system_language()
            avail = list_available_languages()
            if sys_lang in avail:
                self._lang_hint.setStyleSheet("color: #2196F3; font-weight: bold;")
                self._lang_hint.setText(tr("Detected system language: %s") % sys_lang)
            else:
                self._lang_hint.setStyleSheet("color: #FF9800; font-weight: bold;")
                self._lang_hint.setText(tr("Your system language (%s) is not supported — displaying in English") % sys_lang)
            self._lang_hint.show()
        else:
            self._lang_hint.hide()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        data = self._lang_combo.currentData()
        cfg.set("language", "po_file", data if data else "auto")
        cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        from atbcmder.core.config import Config
        Config().set("language", "po_file", "auto")
        self.load_settings()