"""Non-destructive Color & Tone adjustments engine and control panel for ImageEditorDialog."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import tr
from ..core.theme_metrics import font_px, insets, space
from ..utils import cv_tools


@dataclass(frozen=True)
class ColorAdjustments:
    """Parameters for non-destructive color and tone tuning."""

    brightness: int = 0    # -100 .. +100
    contrast: int = 0      # -100 .. +100
    saturation: int = 0    # -100 .. +100
    temperature: int = 0   # -100 (cool) .. +100 (warm)
    sharpen: int = 0       # 0 .. 100

    def is_identity(self) -> bool:
        return (
            self.brightness == 0
            and self.contrast == 0
            and self.saturation == 0
            and self.temperature == 0
            and self.sharpen == 0
        )


def apply_color_adjustments(image: QImage, adj: ColorAdjustments) -> QImage:
    """Apply *adj* to *image* using vectorized numpy + Pillow ops, preserving alpha."""
    if image.isNull() or adj.is_identity():
        return image.copy()

    mat = cv_tools.qimage_to_cv(image)
    has_alpha = mat.ndim == 3 and mat.shape[2] == 4
    rgb = mat[:, :, :3].astype(np.float32)

    if adj.brightness != 0:
        rgb += float(adj.brightness) * 1.28

    if adj.contrast != 0:
        if adj.contrast > 0:
            factor = 1.0 + adj.contrast * 0.015
        else:
            factor = max(0.15, 1.0 + adj.contrast * 0.0085)
        rgb = (rgb - 127.5) * factor + 127.5

    if adj.temperature != 0:
        shift = float(adj.temperature) * 0.45
        rgb[:, :, 0] += shift
        rgb[:, :, 1] += shift * 0.15
        rgb[:, :, 2] -= shift

    if adj.saturation != 0:
        sat_factor = max(0.0, 1.0 + adj.saturation / 100.0)
        luma = (
            0.2126 * rgb[:, :, 0]
            + 0.7152 * rgb[:, :, 1]
            + 0.0722 * rgb[:, :, 2]
        )[:, :, np.newaxis]
        rgb = luma + (rgb - luma) * sat_factor

    rgb_u8 = np.clip(rgb, 0.0, 255.0).astype(np.uint8)

    if adj.sharpen > 0:
        pil_img = Image.fromarray(rgb_u8)
        percent = int(round(adj.sharpen * 2.5))
        pil_img = pil_img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=percent, threshold=2))
        rgb_u8 = np.array(pil_img, dtype=np.uint8)

    if has_alpha:
        out = np.dstack([rgb_u8, mat[:, :, 3]])
    else:
        out = rgb_u8
    return cv_tools.cv_to_qimage(out)


def _signed_value_text(value: int, signed: bool) -> str:
    if signed and value > 0:
        return f"+{value}"
    return str(value)


def _slider_label(key: str) -> str:
    """Static tr() mapping for color slider names so sync_catalogs extracts all keys."""
    return {
        "Brightness": tr("Brightness"),
        "Contrast": tr("Contrast"),
        "Saturation": tr("Saturation"),
        "Temperature": tr("Temperature"),
        "Sharpen": tr("Sharpen"),
    }.get(key, key)


class ColorTonePanel(QWidget):
    """Right-hand tool panel for Color & Tone sliders, Apply/Reset, and Before/After toggle."""

    adjustments_changed = Signal(object)  # emits ColorAdjustments
    apply_requested = Signal(object)      # emits ColorAdjustments
    reset_requested = Signal()
    before_after_toggled = Signal(bool)

    def __init__(
        self,
        icon_loader: Callable[[str], QIcon],
        on_overwrite: Callable[[], object],
        on_save_as: Callable[[], object],
        on_export: Callable[[], object],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_loader = icon_loader

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        self.lbl_title = QLabel(tr("Color & Tone"))
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setStyleSheet(f"font-weight: bold; font-size: {font_px('callout')}px; margin-bottom: 4px;")
        layout.addWidget(self.lbl_title)

        # Compact Before / After comparison toggle
        self.btn_before_after = QPushButton(tr("Before / After"))
        self.btn_before_after.setCheckable(True)
        self.btn_before_after.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_before_after.setToolTip(tr("Toggle comparison with the unadjusted image"))
        self.btn_before_after.toggled.connect(self._on_before_after_toggled)
        layout.addWidget(self.btn_before_after)

        # Five adjustment sliders with compact 2-line rows (no horizontal overflow)
        self._slider_rows: list[tuple[str, QLabel, QLabel, QSlider, bool]] = []
        self.slider_brightness = self._add_slider_row(layout, "Brightness", -100, 100, 0, signed=True)
        self.slider_contrast = self._add_slider_row(layout, "Contrast", -100, 100, 0, signed=True)
        self.slider_saturation = self._add_slider_row(layout, "Saturation", -100, 100, 0, signed=True)
        self.slider_temperature = self._add_slider_row(layout, "Temperature", -100, 100, 0, signed=True)
        self.slider_sharpen = self._add_slider_row(layout, "Sharpen", 0, 100, 0, signed=False)

        # Apply / Reset action row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(space("xs"))
        self.btn_apply = QPushButton(tr("Apply"))
        self.btn_reset = QPushButton(tr("Reset"))
        self.btn_apply.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_reset.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_apply.clicked.connect(self._on_apply_clicked)
        self.btn_reset.clicked.connect(self._on_reset_clicked)
        btn_row.addWidget(self.btn_apply)
        btn_row.addWidget(self.btn_reset)
        layout.addLayout(btn_row)

        layout.addStretch(1)

        # Save / Export actions
        icon_sz = QSize(16, 16)
        save_layout = QVBoxLayout()
        save_layout.setSpacing(space("xs"))
        self.btn_overwrite = QPushButton(icon_loader("document-save.png"), tr("Overwrite"))
        self.btn_overwrite.setIconSize(icon_sz)
        self.btn_overwrite.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_overwrite.clicked.connect(on_overwrite)
        self.btn_save_as = QPushButton(icon_loader("document-save-as.png"), tr("Save As"))
        self.btn_save_as.setIconSize(icon_sz)
        self.btn_save_as.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_save_as.clicked.connect(on_save_as)
        self.btn_export = QPushButton(icon_loader("document-save-as.png"), tr("Export…"))
        self.btn_export.setIconSize(icon_sz)
        self.btn_export.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_export.clicked.connect(on_export)
        save_layout.addWidget(self.btn_overwrite)
        save_layout.addWidget(self.btn_save_as)
        save_layout.addWidget(self.btn_export)
        layout.addLayout(save_layout)

    def _add_slider_row(
        self,
        parent_layout: QVBoxLayout,
        key: str,
        low: int,
        high: int,
        default: int,
        *,
        signed: bool,
    ) -> QSlider:
        row_box = QVBoxLayout()
        row_box.setSpacing(2)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        lbl_name = QLabel(_slider_label(key))
        lbl_val = QLabel(_signed_value_text(default, signed))
        lbl_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lbl_val.setMinimumWidth(34)
        header.addWidget(lbl_name)
        header.addStretch(1)
        header.addWidget(lbl_val)
        row_box.addLayout(header)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setValue(default)
        slider.valueChanged.connect(
            lambda v, lv=lbl_val, s=signed: self._on_slider_changed(v, lv, s)
        )
        row_box.addWidget(slider)
        parent_layout.addLayout(row_box)

        self._slider_rows.append((key, lbl_name, lbl_val, slider, signed))
        return slider

    def current_adjustments(self) -> ColorAdjustments:
        return ColorAdjustments(
            brightness=self.slider_brightness.value(),
            contrast=self.slider_contrast.value(),
            saturation=self.slider_saturation.value(),
            temperature=self.slider_temperature.value(),
            sharpen=self.slider_sharpen.value(),
        )

    def _on_slider_changed(self, value: int, val_label: QLabel, signed: bool) -> None:
        val_label.setText(_signed_value_text(value, signed))
        if self.btn_before_after.isChecked():
            self.btn_before_after.blockSignals(True)
            self.btn_before_after.setChecked(False)
            self._update_before_after_label(False)
            self.btn_before_after.blockSignals(False)
        self.adjustments_changed.emit(self.current_adjustments())

    def _on_before_after_toggled(self, checked: bool) -> None:
        self._update_before_after_label(checked)
        self.before_after_toggled.emit(checked)

    def _update_before_after_label(self, showing_before: bool) -> None:
        if showing_before:
            self.btn_before_after.setText(tr("Showing Original (Before)"))
        else:
            self.btn_before_after.setText(tr("Before / After"))

    def _on_apply_clicked(self) -> None:
        self.apply_requested.emit(self.current_adjustments())

    def _on_reset_clicked(self) -> None:
        self.reset_controls()
        self.reset_requested.emit()

    def reset_controls(self) -> None:
        """Reset sliders and Before/After toggle to neutral without emitting signals."""
        for _key, _lbl, val_lbl, slider, signed in self._slider_rows:
            slider.blockSignals(True)
            slider.setValue(0)
            val_lbl.setText(_signed_value_text(0, signed))
            slider.blockSignals(False)
        self.btn_before_after.blockSignals(True)
        self.btn_before_after.setChecked(False)
        self._update_before_after_label(False)
        self.btn_before_after.blockSignals(False)

    def retranslate_ui(self) -> None:
        self.lbl_title.setText(tr("Color & Tone"))
        self._update_before_after_label(self.btn_before_after.isChecked())
        self.btn_before_after.setToolTip(tr("Toggle comparison with the unadjusted image"))
        for key, lbl_name, _val_lbl, _slider, _signed in self._slider_rows:
            lbl_name.setText(_slider_label(key))
        self.btn_apply.setText(tr("Apply"))
        self.btn_reset.setText(tr("Reset"))
        self.btn_overwrite.setText(tr("Overwrite"))
        self.btn_save_as.setText(tr("Save As"))
        self.btn_export.setText(tr("Export…"))
