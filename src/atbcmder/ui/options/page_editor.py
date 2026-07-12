"""Editor options page — internal editor settings + external editor tool."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QSpinBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QFontComboBox,
                                QLabel, QVBoxLayout, QWidget)
from PySide6.QtGui import QFont

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr


class EditorPage(BaseOptionsPage):
    """Editor configuration options page."""

    page_title = "Editor"
    page_category = "Tools"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # External editor
        self._ext_group = QGroupBox()
        ext_form = QFormLayout(self._ext_group)

        self._ext_enabled_check = QCheckBox()
        self._ext_enabled_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_enabled_check)

        self._ext_path_edit = QLineEdit()
        self._ext_path_edit.textChanged.connect(self.mark_dirty)
        self._ext_path_label = QLabel()
        ext_form.addRow(self._ext_path_label, self._ext_path_edit)

        self._ext_params_edit = QLineEdit()
        self._ext_params_edit.textChanged.connect(self.mark_dirty)
        self._ext_params_label = QLabel()
        ext_form.addRow(self._ext_params_label, self._ext_params_edit)

        self._ext_terminal_check = QCheckBox()
        self._ext_terminal_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_terminal_check)

        layout.addWidget(self._ext_group)

        # Internal editor
        self._int_group = QGroupBox()
        int_form = QFormLayout(self._int_group)

        self._font_combo = QFontComboBox()
        self._font_combo.currentFontChanged.connect(self.mark_dirty)
        self._font_label = QLabel()
        int_form.addRow(self._font_label, self._font_combo)

        self._font_size_spin = QSpinBox()
        self._font_size_spin.setRange(6, 72)
        self._font_size_spin.valueChanged.connect(self.mark_dirty)
        self._font_size_label = QLabel()
        int_form.addRow(self._font_size_label, self._font_size_spin)

        self._tab_spin = QSpinBox()
        self._tab_spin.setRange(1, 32)
        self._tab_spin.valueChanged.connect(self.mark_dirty)
        self._tab_label = QLabel()
        int_form.addRow(self._tab_label, self._tab_spin)

        self._edge_spin = QSpinBox()
        self._edge_spin.setRange(0, 500)
        self._edge_spin.valueChanged.connect(self.mark_dirty)
        self._edge_label = QLabel()
        int_form.addRow(self._edge_label, self._edge_spin)

        self._indent_spin = QSpinBox()
        self._indent_spin.setRange(0, 20)
        self._indent_spin.valueChanged.connect(self.mark_dirty)
        self._indent_label = QLabel()
        int_form.addRow(self._indent_label, self._indent_spin)

        self._wordwrap_check = QCheckBox()
        self._wordwrap_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._wordwrap_check)

        self._findcursor_check = QCheckBox()
        self._findcursor_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._findcursor_check)

        self._wait_spin = QSpinBox()
        self._wait_spin.setRange(0, 10000)
        self._wait_spin.valueChanged.connect(self.mark_dirty)
        self._wait_label = QLabel()
        int_form.addRow(self._wait_label, self._wait_spin)

        layout.addWidget(self._int_group)
        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply all user-visible strings via tr(). Called at build and on
        live language switch."""
        self._ext_group.setTitle(tr("External Editor"))
        self._ext_enabled_check.setText(tr("Use external editor"))
        self._ext_path_label.setText(tr("Program path:"))
        self._ext_params_label.setText(tr("Parameters:"))
        self._ext_terminal_check.setText(tr("Run in terminal"))

        self._int_group.setTitle(tr("Internal Editor"))
        self._font_label.setText(tr("Font:"))
        self._font_size_label.setText(tr("Font size:"))
        self._tab_label.setText(tr("Tab width:"))
        self._edge_label.setText(tr("Right margin:"))
        self._indent_label.setText(tr("Block indent:"))
        self._wordwrap_check.setText(tr("Word wrap"))
        self._findcursor_check.setText(tr("Find word at cursor"))
        self._wait_label.setText(tr("Wait time before open:"))
        self._wait_spin.setSuffix(tr(" ms"))

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        self._ext_enabled_check.setChecked(cfg.get("tools", "editor_enabled", default=False))
        self._ext_path_edit.setText(cfg.get("tools", "editor", default=""))
        self._ext_params_edit.setText(cfg.get("tools", "editor_params", default=""))
        self._ext_terminal_check.setChecked(cfg.get("tools", "editor_run_in_terminal", default=False))

        self._font_combo.setCurrentFont(QFont(cfg.get("editor", "font_name", default="Menlo")))
        self._font_size_spin.setValue(cfg.get("editor", "font_size", default=14))
        self._tab_spin.setValue(cfg.get("editor", "tab_width", default=8))
        self._edge_spin.setValue(cfg.get("editor", "right_edge", default=80))
        self._indent_spin.setValue(cfg.get("editor", "block_indent", default=2))
        self._wordwrap_check.setChecked(cfg.get("editor", "word_wrap", default=False))
        self._findcursor_check.setChecked(cfg.get("editor", "find_word_at_cursor", default=True))
        self._wait_spin.setValue(cfg.get("editor", "wait_time_ms", default=2000))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        cfg.set("tools", "editor_enabled", self._ext_enabled_check.isChecked())
        cfg.set("tools", "editor", self._ext_path_edit.text())
        cfg.set("tools", "editor_params", self._ext_params_edit.text())
        cfg.set("tools", "editor_run_in_terminal", self._ext_terminal_check.isChecked())

        cfg.set("editor", "font_name", self._font_combo.currentFont().family())
        cfg.set("editor", "font_size", self._font_size_spin.value())
        cfg.set("editor", "tab_width", self._tab_spin.value())
        cfg.set("editor", "right_edge", self._edge_spin.value())
        cfg.set("editor", "block_indent", self._indent_spin.value())
        cfg.set("editor", "word_wrap", self._wordwrap_check.isChecked())
        cfg.set("editor", "find_word_at_cursor", self._findcursor_check.isChecked())
        cfg.set("editor", "wait_time_ms", self._wait_spin.value())
        cfg.save()
        self.mark_clean()