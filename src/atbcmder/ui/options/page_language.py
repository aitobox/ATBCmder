"""Language/i18n options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QComboBox, QLabel,
                                QVBoxLayout, QGroupBox)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import list_available_languages, tr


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
        self._lang_combo.setEditable(True)
        self._lang_combo.currentTextChanged.connect(self.mark_dirty)
        self._lang_label = QLabel()
        form.addRow(self._lang_label, self._lang_combo)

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
        self._lang_combo.clear()
        self._lang_combo.addItems(langs)
        current = cfg.get("language", "po_file", default="en")
        idx = self._lang_combo.findText(current)
        if idx >= 0:
            self._lang_combo.setCurrentIndex(idx)

        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("language", "po_file", self._lang_combo.currentText())
        cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        from atbcmder.core.config import Config
        Config().set("language", "po_file", "en")
        self.load_settings()