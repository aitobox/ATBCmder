"""Folder tabs management options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox, QSpinBox,
                                QVBoxLayout, QGroupBox, QLabel)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr


class TabsPage(BaseOptionsPage):
    """Folder tabs configuration options page."""

    page_title = "Folder Tabs"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Tab behavior group
        self._behavior_group = QGroupBox()
        behavior_form = QFormLayout(self._behavior_group)

        self._visible_check = QCheckBox()
        self._visible_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._visible_check)

        self._confirm_close_check = QCheckBox()
        self._confirm_close_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._confirm_close_check)

        self._confirm_locked_check = QCheckBox()
        self._confirm_locked_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._confirm_locked_check)

        self._activate_on_click_check = QCheckBox()
        self._activate_on_click_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._activate_on_click_check)

        self._close_on_dblclick_check = QCheckBox()
        self._close_on_dblclick_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._close_on_dblclick_check)

        self._reuse_check = QCheckBox()
        self._reuse_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._reuse_check)

        self._asterisk_check = QCheckBox()
        self._asterisk_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._asterisk_check)

        layout.addWidget(self._behavior_group)

        # Tab appearance group
        self._appear_group = QGroupBox()
        appear_form = QFormLayout(self._appear_group)

        self._limit_spin = QSpinBox()
        self._limit_spin.setRange(1, 100)
        self._limit_spin.valueChanged.connect(self.mark_dirty)
        self._limit_label = QLabel()
        appear_form.addRow(self._limit_label, self._limit_spin)

        # Combobox items are config keys — left unwrapped.
        self._position_combo = QComboBox()
        for k in ["top", "bottom"]: self._position_combo.addItem("", k)
        self._position_combo.currentTextChanged.connect(self.mark_dirty)
        self._position_label = QLabel()
        appear_form.addRow(self._position_label, self._position_combo)

        self._dblclick_combo = QComboBox()
        for k in ["favorite_tabs", "close_tab", "do_nothing"]: self._dblclick_combo.addItem("", k)
        self._dblclick_combo.currentTextChanged.connect(self.mark_dirty)
        self._dblclick_label = QLabel()
        appear_form.addRow(self._dblclick_label, self._dblclick_combo)

        layout.addWidget(self._appear_group)
        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._behavior_group.setTitle(tr("Tab Behavior"))
        self._visible_check.setText(tr("Always show tab bar"))
        self._confirm_close_check.setText(tr("Confirm close all tabs"))
        self._confirm_locked_check.setText(tr("Confirm close locked tabs"))
        self._activate_on_click_check.setText(tr("Activate panel on tab click"))
        self._close_on_dblclick_check.setText(tr("Close tab on double-click"))
        self._reuse_check.setText(tr("Reuse existing tab when possible"))
        self._asterisk_check.setText(tr("Show asterisk (*) for locked tabs"))

        self._appear_group.setTitle(tr("Tab Appearance"))
        self._limit_label.setText(tr("Max tab name length:"))
        self._position_label.setText(tr("Tab position:"))
        self._dblclick_label.setText(tr("Double-click action:"))

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._visible_check.setChecked(cfg.get("tabs", "always_visible", default=True))
        self._confirm_close_check.setChecked(cfg.get("tabs", "confirm_close_all", default=True))
        self._confirm_locked_check.setChecked(cfg.get("tabs", "confirm_close_locked", default=True))
        self._activate_on_click_check.setChecked(cfg.get("tabs", "activate_panel_on_click", default=True))
        self._close_on_dblclick_check.setChecked(cfg.get("tabs", "close_on_doubleclick", default=True))
        self._reuse_check.setChecked(cfg.get("tabs", "reuse_tab_when_possible", default=True))
        self._asterisk_check.setChecked(cfg.get("tabs", "show_asterisk_for_locked", default=True))
        self._limit_spin.setValue(cfg.get("tabs", "limit", default=32))
        self._position_combo.setCurrentText(cfg.get("tabs", "position", default="top"))
        self._dblclick_combo.setCurrentText(cfg.get("tabs", "action_on_double_click", default="favorite_tabs"))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("tabs", "always_visible", self._visible_check.isChecked())
        cfg.set("tabs", "confirm_close_all", self._confirm_close_check.isChecked())
        cfg.set("tabs", "confirm_close_locked", self._confirm_locked_check.isChecked())
        cfg.set("tabs", "activate_panel_on_click", self._activate_on_click_check.isChecked())
        cfg.set("tabs", "close_on_doubleclick", self._close_on_dblclick_check.isChecked())
        cfg.set("tabs", "reuse_tab_when_possible", self._reuse_check.isChecked())
        cfg.set("tabs", "show_asterisk_for_locked", self._asterisk_check.isChecked())
        cfg.set("tabs", "limit", self._limit_spin.value())
        cfg.set("tabs", "position", self._position_combo.currentData())
        cfg.set("tabs", "action_on_double_click", self._dblclick_combo.currentData())
        cfg.save()
        self.mark_clean()