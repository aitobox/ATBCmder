"""Language/i18n options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QComboBox, QLabel,
                                QVBoxLayout, QGroupBox)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import (list_available_languages, tr, detect_system_language,
                                  get_language_display_name)
from atbcmder.core.i18n import safe_tr
from atbcmder.ui.theme_binding import bind_theme, theme_tokens


class LanguageComboBox(QComboBox):
    """QComboBox supporting language lookup by pure code, prefix, or full display text."""

    def findText(self, text: str, flags: Qt.MatchFlag = Qt.MatchFlag.MatchExactly) -> int:
        idx = super().findText(text, flags)
        if idx >= 0:
            return idx
        idx = self.findData(text)
        if idx >= 0:
            return idx
        for i in range(self.count()):
            item_text = self.itemText(i)
            if item_text.startswith(f"{text} ") or item_text.startswith(f"{text}("):
                return i
        return -1

    def setCurrentText(self, text: str) -> None:
        idx = self.findText(text)
        if idx >= 0:
            self.setCurrentIndex(idx)
            return
        super().setCurrentText(text)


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

        self._lang_combo = LanguageComboBox()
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
        bind_theme(self, self._restyle_hint)

    def _restyle_hint(self) -> None:
        """Re-colour the detection hint for the current appearance."""
        if self._lang_combo.count() > 0:
            self._on_combo_changed(self._lang_combo.currentIndex())

    def retranslate_ui(self) -> None:
        self._group.setTitle(tr("Language"))
        self._lang_label.setText(tr("Language:"))
        self._note.setText(tr("Changes apply immediately. Switch back anytime here."))
        if self._lang_combo.count() > 0:
            model = self._lang_combo.model()
            self._lang_combo.blockSignals(True)
            try:
                if isinstance(model, QStandardItemModel):
                    item0 = model.item(0)
                    if item0 is not None and item0.data(Qt.ItemDataRole.UserRole) == "auto":
                        item0.setText(tr("System Language"))
            finally:
                self._lang_combo.blockSignals(False)
            self._on_combo_changed(self._lang_combo.currentIndex())

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        langs = list_available_languages()
        
        model = QStandardItemModel()
        
        # Add System Language
        sys_item = QStandardItem(tr("System Language"))
        sys_item.setData("auto", Qt.ItemDataRole.UserRole)
        model.appendRow(sys_item)
        
        # Add actual languages
        for lang in langs:
            item = QStandardItem(get_language_display_name(lang))
            item.setData(lang, Qt.ItemDataRole.UserRole)
            model.appendRow(item)
            
        self._lang_combo.setModel(model)
        self._lang_combo.insertSeparator(1)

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
            lang_base = sys_lang.split('_')[0] if sys_lang else "en"
            display_sys_lang = get_language_display_name(sys_lang)
            if sys_lang in avail or lang_base in avail:
                self._lang_hint.setStyleSheet(f"color: {theme_tokens()['accent']}; font-weight: bold;")
                self._lang_hint.setText(safe_tr("Detected system language: %s", display_sys_lang))
            else:
                self._lang_hint.setStyleSheet(f"color: {theme_tokens()['warning']}; font-weight: bold;")
                self._lang_hint.setText(safe_tr("Your system language (%s) is not supported — displaying in English", display_sys_lang))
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