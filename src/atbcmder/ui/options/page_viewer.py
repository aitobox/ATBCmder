"""Viewer options page — internal viewer settings + external viewer tool."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QSpinBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QLabel, QFontComboBox,
                                QPushButton, QFileDialog, QHBoxLayout, QWidget)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr


class ViewerPage(BaseOptionsPage):
    """Viewer configuration options page."""

    page_title = "Viewer"
    page_category = "Tools"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # External viewer group
        self._ext_group = QGroupBox()
        ext_form = QFormLayout(self._ext_group)

        self._ext_enabled_check = QCheckBox()
        self._ext_enabled_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_enabled_check)

        self._ext_path_edit = QLineEdit()
        self._ext_path_edit.textChanged.connect(self.mark_dirty)
        path_row = QHBoxLayout()
        path_row.addWidget(self._ext_path_edit)
        browse_btn = QPushButton("...")
        browse_btn.setMaximumWidth(30)
        browse_btn.clicked.connect(lambda: self._browse(self._ext_path_edit))
        path_row.addWidget(browse_btn)
        path_container = QWidget()
        path_container.setLayout(path_row)
        self._ext_path_label = QLabel()
        ext_form.addRow(self._ext_path_label, path_container)

        self._ext_params_edit = QLineEdit()
        self._ext_params_edit.textChanged.connect(self.mark_dirty)
        self._ext_params_label = QLabel()
        ext_form.addRow(self._ext_params_label, self._ext_params_edit)

        self._ext_terminal_check = QCheckBox()
        self._ext_terminal_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_terminal_check)

        self._ext_keep_check = QCheckBox()
        self._ext_keep_check.toggled.connect(self.mark_dirty)
        ext_form.addRow(self._ext_keep_check)

        layout.addWidget(self._ext_group)

        # Internal viewer group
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

        self._wrap_check = QCheckBox()
        self._wrap_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._wrap_check)

        self._tab_spin = QSpinBox()
        self._tab_spin.setRange(1, 32)
        self._tab_spin.valueChanged.connect(self.mark_dirty)
        self._tab_label = QLabel()
        int_form.addRow(self._tab_label, self._tab_spin)

        self._maxwidth_spin = QSpinBox()
        self._maxwidth_spin.setRange(100, 100000)
        self._maxwidth_spin.valueChanged.connect(self.mark_dirty)
        self._maxwidth_label = QLabel()
        int_form.addRow(self._maxwidth_label, self._maxwidth_spin)

        self._margin_spin = QSpinBox()
        self._margin_spin.setRange(0, 100)
        self._margin_spin.valueChanged.connect(self.mark_dirty)
        self._margin_label = QLabel()
        int_form.addRow(self._margin_label, self._margin_spin)

        self._caret_check = QCheckBox()
        self._caret_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._caret_check)

        self._autocopy_check = QCheckBox()
        self._autocopy_check.toggled.connect(self.mark_dirty)
        int_form.addRow(self._autocopy_check)

        layout.addWidget(self._int_group)

        # Image viewing group
        self._img_group = QGroupBox()
        img_form = QFormLayout(self._img_group)

        self._stretch_check = QCheckBox()
        self._stretch_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._stretch_check)

        self._stretch_large_check = QCheckBox()
        self._stretch_large_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._stretch_large_check)

        self._exif_check = QCheckBox()
        self._exif_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._exif_check)

        self._transparency_check = QCheckBox()
        self._transparency_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._transparency_check)

        self._center_check = QCheckBox()
        self._center_check.toggled.connect(self.mark_dirty)
        img_form.addRow(self._center_check)

        layout.addWidget(self._img_group)
        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._ext_group.setTitle(tr("External Viewer"))
        self._ext_enabled_check.setText(tr("Use external viewer"))
        self._ext_path_label.setText(tr("Program path:"))
        self._ext_params_label.setText(tr("Parameters:"))
        self._ext_terminal_check.setText(tr("Run in terminal"))
        self._ext_keep_check.setText(tr("Keep terminal open"))

        self._int_group.setTitle(tr("Internal Viewer"))
        self._font_label.setText(tr("Font:"))
        self._font_size_label.setText(tr("Font size:"))
        self._wrap_check.setText(tr("Wrap text"))
        self._tab_label.setText(tr("Tab size:"))
        self._maxwidth_label.setText(tr("Max text width:"))
        self._margin_label.setText(tr("Left margin:"))
        self._caret_check.setText(tr("Show caret"))
        self._autocopy_check.setText(tr("Auto-copy selection"))

        self._img_group.setTitle(tr("Image Viewing"))
        self._stretch_check.setText(tr("Stretch images"))
        self._stretch_large_check.setText(tr("Stretch only large images"))
        self._exif_check.setText(tr("Auto-rotate by EXIF"))
        self._transparency_check.setText(tr("Show transparency"))
        self._center_check.setText(tr("Center images"))

    def _browse(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Select program"))
        if path:
            edit.setText(path)

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._ext_enabled_check.setChecked(cfg.get("tools", "viewer_enabled", default=False))
        self._ext_path_edit.setText(cfg.get("tools", "viewer", default=""))
        self._ext_params_edit.setText(cfg.get("tools", "viewer_params", default=""))
        self._ext_terminal_check.setChecked(cfg.get("tools", "viewer_run_in_terminal", default=False))

        font_name = cfg.get("viewer", "font_name", default="Menlo")
        from PySide6.QtGui import QFont
        self._font_combo.setCurrentFont(QFont(font_name))
        self._font_size_spin.setValue(cfg.get("viewer", "font_size", default=14))
        self._wrap_check.setChecked(cfg.get("viewer", "wrap_text", default=False))
        self._tab_spin.setValue(cfg.get("viewer", "tab_size", default=8))
        self._maxwidth_spin.setValue(cfg.get("viewer", "max_text_width", default=1024))
        self._margin_spin.setValue(cfg.get("viewer", "left_margin", default=4))
        self._caret_check.setChecked(cfg.get("viewer", "show_caret", default=False))
        self._autocopy_check.setChecked(cfg.get("viewer", "auto_copy", default=True))

        self._stretch_check.setChecked(cfg.get("viewer", "image_stretch", default=False))
        self._stretch_large_check.setChecked(cfg.get("viewer", "image_stretch_only_large", default=True))
        self._exif_check.setChecked(cfg.get("viewer", "image_exif_rotate", default=True))
        self._transparency_check.setChecked(cfg.get("viewer", "image_show_transparency", default=False))
        self._center_check.setChecked(cfg.get("viewer", "image_center", default=True))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("tools", "viewer_enabled", self._ext_enabled_check.isChecked())
        cfg.set("tools", "viewer", self._ext_path_edit.text())
        cfg.set("tools", "viewer_params", self._ext_params_edit.text())
        cfg.set("tools", "viewer_run_in_terminal", self._ext_terminal_check.isChecked())

        cfg.set("viewer", "font_name", self._font_combo.currentFont().family())
        cfg.set("viewer", "font_size", self._font_size_spin.value())
        cfg.set("viewer", "wrap_text", self._wrap_check.isChecked())
        cfg.set("viewer", "tab_size", self._tab_spin.value())
        cfg.set("viewer", "max_text_width", self._maxwidth_spin.value())
        cfg.set("viewer", "left_margin", self._margin_spin.value())
        cfg.set("viewer", "show_caret", self._caret_check.isChecked())
        cfg.set("viewer", "auto_copy", self._autocopy_check.isChecked())

        cfg.set("viewer", "image_stretch", self._stretch_check.isChecked())
        cfg.set("viewer", "image_stretch_only_large", self._stretch_large_check.isChecked())
        cfg.set("viewer", "image_exif_rotate", self._exif_check.isChecked())
        cfg.set("viewer", "image_show_transparency", self._transparency_check.isChecked())
        cfg.set("viewer", "image_center", self._center_check.isChecked())
        cfg.save()
        self.mark_clean()