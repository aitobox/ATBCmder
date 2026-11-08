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

        self._open_near_current_check = QCheckBox()
        self._open_near_current_check.toggled.connect(self.mark_dirty)
        behavior_form.addRow(self._open_near_current_check)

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

        self._position_combo = QComboBox()
        self._position_combo.currentIndexChanged.connect(self.mark_dirty)
        self._position_label = QLabel()
        appear_form.addRow(self._position_label, self._position_combo)

        self._dblclick_combo = QComboBox()
        self._dblclick_combo.currentIndexChanged.connect(self.mark_dirty)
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
        self._open_near_current_check.setText(tr("Open new tabs next to the current tab"))
        self._asterisk_check.setText(tr("Show asterisk (*) for locked tabs"))

        self._appear_group.setTitle(tr("Tab Appearance"))
        self._limit_label.setText(tr("Max tab name length:"))
        self._position_label.setText(tr("Tab position:"))
        self._dblclick_label.setText(tr("Double-click action:"))

        # Repopulate position combo with translated labels, preserving current selection
        _pos_current = self._position_combo.currentData()
        self._position_combo.blockSignals(True)
        self._position_combo.clear()
        for label, key in [
            (tr("Top"), "top"),
            (tr("Bottom"), "bottom"),
        ]:
            self._position_combo.addItem(label, key)
        _pos_idx = self._position_combo.findData(_pos_current)
        self._position_combo.setCurrentIndex(_pos_idx if _pos_idx >= 0 else 0)
        self._position_combo.blockSignals(False)

        # Repopulate double-click combo with translated labels, preserving current selection
        _dc_current = self._dblclick_combo.currentData()
        self._dblclick_combo.blockSignals(True)
        self._dblclick_combo.clear()
        for label, key in [
            (tr("Open favorite tabs"), "favorite_tabs"),
            (tr("Close tab"), "close_tab"),
            (tr("Do nothing"), "do_nothing"),
        ]:
            self._dblclick_combo.addItem(label, key)
        _dc_idx = self._dblclick_combo.findData(_dc_current)
        self._dblclick_combo.setCurrentIndex(_dc_idx if _dc_idx >= 0 else 0)
        self._dblclick_combo.blockSignals(False)

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._visible_check.setChecked(cfg.get("tabs", "always_visible", default=True))
        self._confirm_close_check.setChecked(cfg.get("tabs", "confirm_close_all", default=True))
        self._confirm_locked_check.setChecked(cfg.get("tabs", "confirm_close_locked", default=True))
        self._activate_on_click_check.setChecked(cfg.get("tabs", "activate_panel_on_click", default=True))
        self._close_on_dblclick_check.setChecked(cfg.get("tabs", "close_on_doubleclick", default=True))
        self._reuse_check.setChecked(cfg.get("tabs", "reuse_tab_when_possible", default=True))
        self._open_near_current_check.setChecked(cfg.get("tabs", "open_new_near_current", default=True))
        self._asterisk_check.setChecked(cfg.get("tabs", "show_asterisk_for_locked", default=True))
        self._limit_spin.setValue(cfg.get("tabs", "limit", default=32))

        pos_key = cfg.get("tabs", "position", default="top")
        pos_idx = self._position_combo.findData(pos_key)
        self._position_combo.setCurrentIndex(pos_idx if pos_idx >= 0 else 0)

        dc_key = cfg.get("tabs", "action_on_double_click", default="favorite_tabs")
        dc_idx = self._dblclick_combo.findData(dc_key)
        self._dblclick_combo.setCurrentIndex(dc_idx if dc_idx >= 0 else 0)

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
        cfg.set("tabs", "open_new_near_current", self._open_near_current_check.isChecked())
        cfg.set("tabs", "show_asterisk_for_locked", self._asterisk_check.isChecked())
        cfg.set("tabs", "limit", self._limit_spin.value())
        cfg.set("tabs", "position", self._position_combo.currentData())
        cfg.set("tabs", "action_on_double_click", self._dblclick_combo.currentData())
        cfg.save()
        self.mark_clean()