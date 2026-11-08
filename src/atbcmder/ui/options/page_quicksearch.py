"""Quick search/filter options page."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QGroupBox,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.config import Config
from atbcmder.core.i18n import tr
from atbcmder.ui.options.base_page import BaseOptionsPage


class QuickSearchPage(BaseOptionsPage):
    page_title = "Quick Search/Filter"
    page_category = "General"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._exact_group = QGroupBox(self)
        exact_layout = QVBoxLayout(self._exact_group)
        self._beginning_check = QCheckBox(self._exact_group)
        self._ending_check = QCheckBox(self._exact_group)
        exact_layout.addWidget(self._beginning_check)
        exact_layout.addWidget(self._ending_check)
        layout.addWidget(self._exact_group)

        self._items_group = QGroupBox(self)
        items_layout = QVBoxLayout(self._items_group)
        self._files_radio = QRadioButton(self._items_group)
        self._directories_radio = QRadioButton(self._items_group)
        self._both_radio = QRadioButton(self._items_group)
        self._items_buttons = QButtonGroup(self)
        for button in (self._files_radio, self._directories_radio, self._both_radio):
            self._items_buttons.addButton(button)
            items_layout.addWidget(button)
        layout.addWidget(self._items_group)

        self._case_group = QGroupBox(self)
        case_layout = QVBoxLayout(self._case_group)
        self._case_sensitive_radio = QRadioButton(self._case_group)
        self._case_insensitive_radio = QRadioButton(self._case_group)
        self._case_buttons = QButtonGroup(self)
        self._case_buttons.addButton(self._case_sensitive_radio)
        self._case_buttons.addButton(self._case_insensitive_radio)
        case_layout.addWidget(self._case_sensitive_radio)
        case_layout.addWidget(self._case_insensitive_radio)
        layout.addWidget(self._case_group)

        self._options_group = QGroupBox(self)
        options_layout = QVBoxLayout(self._options_group)
        self._autohide_check = QCheckBox(self._options_group)
        self._save_session_check = QCheckBox(self._options_group)
        self._filter_only_check = QCheckBox(self._options_group)
        self._pinyin_check = QCheckBox(self._options_group)
        options_layout.addWidget(self._filter_only_check)
        options_layout.addWidget(self._pinyin_check)
        options_layout.addWidget(self._autohide_check)
        options_layout.addWidget(self._save_session_check)
        layout.addWidget(self._options_group)
        layout.addStretch()

        self._case_check = self._case_sensitive_radio
        for button in (
            self._beginning_check,
            self._ending_check,
            self._files_radio,
            self._directories_radio,
            self._both_radio,
            self._case_sensitive_radio,
            self._case_insensitive_radio,
            self._autohide_check,
            self._save_session_check,
            self._filter_only_check,
            self._pinyin_check,
        ):
            button.toggled.connect(self.mark_dirty)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._exact_group.setTitle(tr("Exact name match"))
        self._beginning_check.setText(tr("Beginning (name must start with first typed character)"))
        self._ending_check.setText(tr("Ending (last character before a typed dot . must match)"))
        self._items_group.setTitle(tr("Search for these items"))
        self._files_radio.setText(tr("Files"))
        self._directories_radio.setText(tr("Directories"))
        self._both_radio.setText(tr("Files and Directories"))
        self._case_group.setTitle(tr("Search case"))
        self._case_sensitive_radio.setText(tr("Sensitive"))
        self._case_insensitive_radio.setText(tr("Insensitive"))
        self._options_group.setTitle(tr("Options"))
        self._autohide_check.setText(tr("Hide filter panel when not focused"))
        self._save_session_check.setText(tr("Keep saving setting modifications for next session"))
        self._filter_only_check.setText(tr("Only show matching files/directories (Filter mode)"))
        self._filter_only_check.setToolTip(
            tr("Quick search hides non-matching items, so Select All, Copy, Move and Pack act only on the matches")
        )
        self._pinyin_check.setText(tr("Enable Chinese Pinyin abbreviation search (e.g. 'gz' for '工作'/'工资')"))
        self._pinyin_check.setToolTip(
            tr("Match Chinese names by pinyin initials or full pinyin starting at any Chinese character, e.g. 'gz' finds '2024工作总结.docx'")
        )

    def load_settings(self) -> None:
        cfg = Config()
        self._beginning_check.setChecked(cfg.get("quick_search", "match_beginning", default=True))
        self._ending_check.setChecked(cfg.get("quick_search", "match_ending", default=True))

        items = cfg.get("quick_search", "items", default="files_and_directories")
        if items == "files":
            self._files_radio.setChecked(True)
        elif items == "directories":
            self._directories_radio.setChecked(True)
        else:
            self._both_radio.setChecked(True)

        if cfg.get("quick_search", "case_sensitive", default=False):
            self._case_sensitive_radio.setChecked(True)
        else:
            self._case_insensitive_radio.setChecked(True)

        self._autohide_check.setChecked(cfg.get("quick_filter", "auto_hide", default=True))
        self._save_session_check.setChecked(cfg.get("quick_filter", "save_session", default=False))
        self._filter_only_check.setChecked(bool(cfg.get("quick_search", "filter_only", default=False)))
        self._pinyin_check.setChecked(bool(cfg.get("quick_search", "pinyin_search", default=True)))
        self.mark_clean()

    def save_settings(self) -> None:
        cfg = Config()
        if self._files_radio.isChecked():
            items = "files"
        elif self._directories_radio.isChecked():
            items = "directories"
        else:
            items = "files_and_directories"

        cfg.set("quick_search", "match_beginning", self._beginning_check.isChecked())
        cfg.set("quick_search", "match_ending", self._ending_check.isChecked())
        cfg.set("quick_search", "case_sensitive", self._case_sensitive_radio.isChecked())
        cfg.set("quick_search", "items", items)
        cfg.set("quick_search", "filter_only", self._filter_only_check.isChecked())
        cfg.set("quick_search", "pinyin_search", self._pinyin_check.isChecked())
        cfg.set("quick_filter", "auto_hide", self._autohide_check.isChecked())
        cfg.set("quick_filter", "save_session", self._save_session_check.isChecked())
        cfg.save()
        self.mark_clean()
