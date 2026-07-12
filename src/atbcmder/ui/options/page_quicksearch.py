"""Quick search/filter options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox,
                                QVBoxLayout, QGroupBox, QLabel,
                                QWidget)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr


class QuickSearchPage(BaseOptionsPage):
    """Quick search and quick filter configuration options page."""

    page_title = "Quick Search/Filter"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Quick Search group
        self._search_group = QGroupBox()
        search_form = QFormLayout(self._search_group)

        self._beginning_check = QCheckBox()
        self._beginning_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._beginning_check)

        self._ending_check = QCheckBox()
        self._ending_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._ending_check)

        self._case_check = QCheckBox()
        self._case_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._case_check)

        self._diacritics_check = QCheckBox()
        self._diacritics_check.toggled.connect(self.mark_dirty)
        search_form.addRow(self._diacritics_check)

        # Combobox items are config keys — left unwrapped.
        self._items_combo = QComboBox()
        self._items_combo.addItems(["files_and_directories", "files", "directories"])
        self._items_combo.currentTextChanged.connect(self.mark_dirty)
        self._items_label = QLabel()
        search_form.addRow(self._items_label, self._items_combo)

        layout.addWidget(self._search_group)

        # Quick Filter group
        self._filter_group = QGroupBox()
        filter_form = QFormLayout(self._filter_group)

        self._autohide_check = QCheckBox()
        self._autohide_check.toggled.connect(self.mark_dirty)
        filter_form.addRow(self._autohide_check)

        self._save_session_check = QCheckBox()
        self._save_session_check.toggled.connect(self.mark_dirty)
        filter_form.addRow(self._save_session_check)

        layout.addWidget(self._filter_group)
        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._search_group.setTitle(tr("Quick Search"))
        self._beginning_check.setText(tr("Match beginning of filename"))
        self._ending_check.setText(tr("Match ending of filename"))
        self._case_check.setText(tr("Case sensitive"))
        self._diacritics_check.setText(tr("Diacritics sensitive"))
        self._items_label.setText(tr("Items to search:"))

        self._filter_group.setTitle(tr("Quick Filter"))
        self._autohide_check.setText(tr("Auto-hide filter bar when empty"))
        self._save_session_check.setText(tr("Save session modifications"))

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._beginning_check.setChecked(cfg.get("quick_search", "match_beginning", default=True))
        self._ending_check.setChecked(cfg.get("quick_search", "match_ending", default=True))
        self._case_check.setChecked(cfg.get("quick_search", "case_sensitive", default=False))
        self._diacritics_check.setChecked(cfg.get("quick_search", "diacritics", default=True))
        self._items_combo.setCurrentText(cfg.get("quick_search", "items", default="files_and_directories"))
        self._autohide_check.setChecked(cfg.get("quick_filter", "auto_hide", default=True))
        self._save_session_check.setChecked(cfg.get("quick_filter", "save_session", default=False))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("quick_search", "match_beginning", self._beginning_check.isChecked())
        cfg.set("quick_search", "match_ending", self._ending_check.isChecked())
        cfg.set("quick_search", "case_sensitive", self._case_check.isChecked())
        cfg.set("quick_search", "diacritics", self._diacritics_check.isChecked())
        cfg.set("quick_search", "items", self._items_combo.currentText())
        cfg.set("quick_filter", "auto_hide", self._autohide_check.isChecked())
        cfg.set("quick_filter", "save_session", self._save_session_check.isChecked())
        cfg.save()
        self.mark_clean()