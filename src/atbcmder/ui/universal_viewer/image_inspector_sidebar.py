"""Dockable Inspector Sidebar for ImagePanel: EXIF/GPS metadata, RGB Histogram, and Eyedropper."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.core.image_metadata import extract_categorized_metadata
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.utils import _is_dark_mode


def _inspector_is_dark() -> bool:
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # ThemeManager unavailable in isolated tests; default to light mode
        return False


@dataclass(frozen=True, slots=True)
class PixelColorInfo:
    """Sampled pixel coordinates and color channels for the Eyedropper readout."""

    x: int
    y: int
    r: int
    g: int
    b: int
    a: int

    @property
    def hex_rgb(self) -> str:
        return f"#{self.r:02X}{self.g:02X}{self.b:02X}"

    @property
    def hex_rgba(self) -> str:
        return f"#{self.r:02X}{self.g:02X}{self.b:02X}{self.a:02X}"


def compute_rgb_histogram(image: Optional[QImage]) -> tuple[list[int], list[int], list[int]]:
    """Compute 256-bin R, G, B histograms from *image* (downsampling huge images for speed)."""
    zeros = [0] * 256
    if image is None or image.isNull() or image.width() <= 0 or image.height() <= 0:
        return list(zeros), list(zeros), list(zeros)

    work = image
    # Downsample images larger than ~512px max dimension so histogram stays < 5ms.
    if work.width() > 512 or work.height() > 512:
        work = work.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)

    if work.format() != QImage.Format.Format_RGBA8888:
        work = work.convertToFormat(QImage.Format.Format_RGBA8888)

    w = work.width()
    h = work.height()
    bpl = work.bytesPerLine()
    raw = bytes(work.constBits())

    r_bins = [0] * 256
    g_bins = [0] * 256
    b_bins = [0] * 256

    try:
        import numpy as np  # Optional fast path
        arr = np.frombuffer(raw, dtype=np.uint8).reshape(h, bpl)[:, : w * 4].reshape(h, w, 4)
        r_bins = np.bincount(arr[:, :, 0].ravel(), minlength=256).tolist()
        g_bins = np.bincount(arr[:, :, 1].ravel(), minlength=256).tolist()
        b_bins = np.bincount(arr[:, :, 2].ravel(), minlength=256).tolist()
        return r_bins, g_bins, b_bins
    except (ImportError, ValueError, TypeError):
        pass  # Fall through to pure-Python path

    # Pure-Python fallback
    row_bytes = w * 4
    for y in range(h):
        base = y * bpl
        row = raw[base : base + row_bytes]
        for v in row[0::4]:
            r_bins[v] += 1
        for v in row[1::4]:
            g_bins[v] += 1
        for v in row[2::4]:
            b_bins[v] += 1

    return r_bins, g_bins, b_bins


class HistogramWidget(QWidget):
    """Compact theme-aware RGB histogram curve widget."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(96)
        self.setMinimumWidth(200)
        self.r_hist: list[int] = [0] * 256
        self.g_hist: list[int] = [0] * 256
        self.b_hist: list[int] = [0] * 256
        self._has_data: bool = False

    def set_image(self, image: Optional[QImage]) -> None:
        if image is None or image.isNull():
            self.clear()
            return
        self.r_hist, self.g_hist, self.b_hist = compute_rgb_histogram(image)
        self._has_data = any(self.r_hist) or any(self.g_hist) or any(self.b_hist)
        self.update()

    def clear(self) -> None:
        self.r_hist = [0] * 256
        self.g_hist = [0] * 256
        self.b_hist = [0] * 256
        self._has_data = False
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        dark = _inspector_is_dark()
        rect = self.rect().adjusted(1, 1, -1, -1)
        bg = QColor("#1C1C1E") if dark else QColor("#F2F2F7")
        border = QColor(255, 255, 255, 28) if dark else QColor(0, 0, 0, 26)
        grid = QColor(255, 255, 255, 18) if dark else QColor(0, 0, 0, 16)

        painter.setPen(QPen(border, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 6.0, 6.0)

        # Subtle vertical quartile grid lines
        painter.setPen(QPen(grid, 1.0))
        for q in (1, 2, 3):
            gx = rect.left() + (rect.width() * q) / 4.0
            painter.drawLine(int(gx), rect.top() + 2, int(gx), rect.bottom() - 2)

        if not self._has_data:
            painter.setPen(QColor("#8E8E93"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr("No histogram data"))
            painter.end()
            return

        # Peak value (ignore extreme 0/255 clipping spikes if interior has signal)
        interior_max = max(
            max(self.r_hist[1:255], default=0),
            max(self.g_hist[1:255], default=0),
            max(self.b_hist[1:255], default=0),
        )
        overall_max = max(max(self.r_hist), max(self.g_hist), max(self.b_hist), 1)
        peak = interior_max if interior_max > 0 else overall_max

        inner = rect.adjusted(4, 6, -4, -4)
        w = max(1, inner.width())
        h = max(1, inner.height())
        base_y = float(inner.bottom())

        channels = (
            (self.r_hist, QColor(255, 69, 58, 190), QColor(255, 69, 58, 60)),
            (self.g_hist, QColor(48, 209, 88, 190), QColor(48, 209, 88, 60)),
            (self.b_hist, QColor(10, 132, 255, 190), QColor(10, 132, 255, 60)),
        )

        for bins, stroke_color, fill_color in channels:
            path = QPainterPath()
            path.moveTo(float(inner.left()), base_y)
            for idx in range(256):
                x = inner.left() + (idx / 255.0) * w
                ratio = min(1.0, bins[idx] / float(peak))
                y = base_y - ratio * h
                path.lineTo(x, y)
            path.lineTo(float(inner.right()), base_y)
            path.closeSubpath()

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill_color)
            painter.drawPath(path)

            # Crisp top stroke
            stroke_path = QPainterPath()
            for idx in range(256):
                x = inner.left() + (idx / 255.0) * w
                ratio = min(1.0, bins[idx] / float(peak))
                y = base_y - ratio * h
                if idx == 0:
                    stroke_path.moveTo(x, y)
                else:
                    stroke_path.lineTo(x, y)
            painter.setPen(QPen(stroke_color, 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(stroke_path)

        painter.end()


class ImageInspectorSidebar(QFrame):
    """Toggleable right-side inspector drawer displaying RGB histogram, eyedropper & EXIF/GPS."""

    eyedropper_toggled = Signal(bool)
    close_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ImageInspectorSidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(290)

        self._last_pixel: Optional[PixelColorInfo] = None
        self._last_filepath: str = ""
        self._last_width: Optional[int] = None
        self._last_height: Optional[int] = None
        self._last_metadata: dict[str, Any] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("sm"))

        # Header row
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        self.lbl_title = QLabel(tr("Inspector"), self)
        title_font = QFont()
        title_font.setBold(True)
        self.lbl_title.setFont(title_font)
        self.btn_close = QPushButton("×", self)
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.clicked.connect(self.close_requested.emit)
        header_row.addWidget(self.lbl_title)
        header_row.addStretch()
        header_row.addWidget(self.btn_close)
        layout.addLayout(header_row)

        # RGB Histogram section
        self.lbl_hist_section = QLabel(tr("RGB Histogram"), self)
        layout.addWidget(self.lbl_hist_section)
        self.histogram = HistogramWidget(self)
        layout.addWidget(self.histogram)

        # Eyedropper / Pixel Color section
        color_header = QHBoxLayout()
        color_header.setContentsMargins(0, 0, 0, 0)
        self.lbl_color_section = QLabel(tr("Pixel Color"), self)
        self.btn_eyedropper = QPushButton(tr("Eyedropper"), self)
        self.btn_eyedropper.setCheckable(True)
        self.btn_eyedropper.toggled.connect(self.eyedropper_toggled.emit)
        color_header.addWidget(self.lbl_color_section)
        color_header.addStretch()
        color_header.addWidget(self.btn_eyedropper)
        layout.addLayout(color_header)

        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(space("sm"))
        self.swatch_label = QLabel(self)
        self.swatch_label.setFixedSize(36, 36)
        self.swatch_label.setObjectName("InspectorColorSwatch")

        color_info_col = QVBoxLayout()
        color_info_col.setContentsMargins(0, 0, 0, 0)
        color_info_col.setSpacing(2)
        self.lbl_coords = QLabel(tr("Pos: —"), self)
        self.lbl_rgb = QLabel("RGB: —", self)
        self.lbl_hex = QLabel("HEX: —", self)
        color_info_col.addWidget(self.lbl_coords)
        color_info_col.addWidget(self.lbl_rgb)
        color_info_col.addWidget(self.lbl_hex)

        self.btn_copy_hex = QPushButton(tr("Copy"), self)
        self.btn_copy_hex.setEnabled(False)
        self.btn_copy_hex.clicked.connect(self.copy_current_hex)

        swatch_row.addWidget(self.swatch_label)
        swatch_row.addLayout(color_info_col, 1)
        swatch_row.addWidget(self.btn_copy_hex)
        layout.addLayout(swatch_row)

        self.lbl_eyedropper_hint = QLabel(tr("Click image in eyedropper mode to copy HEX"), self)
        self.lbl_eyedropper_hint.setWordWrap(True)
        layout.addWidget(self.lbl_eyedropper_hint)

        # EXIF & GPS Metadata Table
        self.lbl_exif_section = QLabel(tr("EXIF & Metadata"), self)
        layout.addWidget(self.lbl_exif_section)

        self.metadata_table = QTableWidget(self)
        self.metadata_table.setColumnCount(2)
        self.metadata_table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        self.metadata_table.verticalHeader().setVisible(False)
        self.metadata_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.metadata_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.metadata_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.metadata_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.metadata_table.setWordWrap(False)
        layout.addWidget(self.metadata_table, 1)

        self.apply_theme()
        self.retranslate_ui()

    def set_eyedropper_checked(self, checked: bool) -> None:
        if self.btn_eyedropper.isChecked() != checked:
            self.btn_eyedropper.blockSignals(True)
            self.btn_eyedropper.setChecked(checked)
            self.btn_eyedropper.blockSignals(False)

    def set_image_data(
        self,
        image: Optional[QImage],
        metadata: dict[str, Any],
        filepath: str = "",
        *,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> None:
        self._last_filepath = filepath
        self._last_metadata = dict(metadata)
        self._last_width = width if width is not None else (image.width() if image and not image.isNull() else None)
        self._last_height = height if height is not None else (image.height() if image and not image.isNull() else None)
        self.histogram.set_image(image)
        self._populate_metadata_table()

    def _populate_metadata_table(self) -> None:
        self.metadata_table.setRowCount(0)
        sections: list[tuple[str, list[tuple[str, str]]]] = []
        if self._last_filepath:
            sections = extract_categorized_metadata(
                self._last_filepath,
                width=self._last_width,
                height=self._last_height,
            )
        elif self._last_metadata:
            sections = [("Metadata", [(str(k), str(v)) for k, v in self._last_metadata.items()])]

        if not sections:
            return

        dark = _inspector_is_dark()
        section_bg = QColor("#2C2C2E") if dark else QColor("#E5E5EA")
        section_fg = QColor("#EBEBF5") if dark else QColor("#1C1C1E")
        bold_font = QFont()
        bold_font.setBold(True)

        row = 0
        for section_name, rows in sections:
            self.metadata_table.insertRow(row)
            header_item = QTableWidgetItem(tr(section_name))  # i18n: dynamic
            header_item.setFont(bold_font)
            header_item.setBackground(section_bg)
            header_item.setForeground(section_fg)
            val_placeholder = QTableWidgetItem("")
            val_placeholder.setBackground(section_bg)
            self.metadata_table.setItem(row, 0, header_item)
            self.metadata_table.setItem(row, 1, val_placeholder)
            self.metadata_table.setSpan(row, 0, 1, 2)
            row += 1

            for key, val in rows:
                self.metadata_table.insertRow(row)
                self.metadata_table.setItem(row, 0, QTableWidgetItem(str(key)))
                val_item = QTableWidgetItem(str(val))
                val_item.setToolTip(str(val))
                self.metadata_table.setItem(row, 1, val_item)
                row += 1

    def set_pixel_color(self, info: Optional[PixelColorInfo]) -> None:
        self._last_pixel = info
        if info is None:
            self.lbl_coords.setText(tr("Pos: —"))
            self.lbl_rgb.setText("RGB: —")
            self.lbl_hex.setText("HEX: —")
            self.btn_copy_hex.setEnabled(False)
            self._update_swatch_style(None)
            return

        self.lbl_coords.setText(f"X: {info.x}, Y: {info.y}")
        self.lbl_rgb.setText(f"RGBA: {info.r}, {info.g}, {info.b}, {info.a}")
        self.lbl_hex.setText(f"HEX: {info.hex_rgb}")
        self.btn_copy_hex.setEnabled(True)
        self._update_swatch_style(QColor(info.r, info.g, info.b, info.a))

    def copy_current_hex(self) -> Optional[str]:
        if self._last_pixel is None:
            return None
        hex_code = self._last_pixel.hex_rgb
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(hex_code)
        return hex_code

    def _update_swatch_style(self, color: Optional[QColor]) -> None:
        dark = _inspector_is_dark()
        border = "rgba(255,255,255,0.25)" if dark else "rgba(0,0,0,0.22)"
        if color is None:
            bg = "rgba(255,255,255,0.06)" if dark else "rgba(0,0,0,0.05)"
        else:
            bg = f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha() / 255.0:.3f})"
        self.swatch_label.setStyleSheet(
            f"QLabel#InspectorColorSwatch {{ background-color: {bg}; border: 1px solid {border}; border-radius: 6px; }}"
        )

    def clear(self) -> None:
        self._last_filepath = ""
        self._last_metadata.clear()
        self._last_width = None
        self._last_height = None
        self.histogram.clear()
        self.set_pixel_color(None)
        self.metadata_table.setRowCount(0)

    def apply_theme(self) -> None:
        dark = _inspector_is_dark()
        if dark:
            bg = "#161618"
            border = "rgba(255, 255, 255, 0.12)"
            fg = "#F5F5F7"
            sub = "#AEAEB2"
            btn_bg = "rgba(255, 255, 255, 0.10)"
            btn_hover = "rgba(255, 255, 255, 0.18)"
            table_bg = "#1C1C1E"
        else:
            bg = "#F8F8FA"
            border = "rgba(0, 0, 0, 0.12)"
            fg = "#1C1C1E"
            sub = "#636366"
            btn_bg = "rgba(0, 0, 0, 0.06)"
            btn_hover = "rgba(0, 0, 0, 0.12)"
            table_bg = "#FFFFFF"

        self.setStyleSheet(
            f"QFrame#ImageInspectorSidebar {{ background-color: {bg}; border-left: 1px solid {border}; color: {fg}; }}"
            f"QLabel {{ color: {fg}; font-size: {font_px('caption')}px; }}"
            f"QPushButton {{ background: {btn_bg}; color: {fg}; border: 1px solid {border}; "
            f"border-radius: 5px; padding: 3px 8px; font-size: {font_px('caption')}px; }}"
            f"QPushButton:hover {{ background: {btn_hover}; }}"
            f"QPushButton:checked {{ background: #0A84FF; color: #FFFFFF; border-color: #0A84FF; }}"
            f"QTableWidget {{ background: {table_bg}; color: {fg}; border: 1px solid {border}; "
            f"border-radius: 6px; font-size: {font_px('caption')}px; }}"
        )
        self.lbl_eyedropper_hint.setStyleSheet(f"color: {sub}; font-size: {font_px('caption')}px;")
        self._update_swatch_style(
            QColor(self._last_pixel.r, self._last_pixel.g, self._last_pixel.b, self._last_pixel.a)
            if self._last_pixel else None
        )
        self.histogram.update()
        if self._last_filepath or self._last_metadata:
            self._populate_metadata_table()

    def retranslate_ui(self) -> None:
        self.lbl_title.setText(tr("Inspector"))
        self.btn_close.setToolTip(tr("Close Inspector"))
        self.btn_close.setAccessibleName(tr("Close Inspector"))
        self.lbl_hist_section.setText(tr("RGB Histogram"))
        self.lbl_color_section.setText(tr("Pixel Color"))
        self.btn_eyedropper.setText(tr("Eyedropper"))
        self.btn_eyedropper.setToolTip(tr("Pick pixel color from image"))
        self.btn_copy_hex.setText(tr("Copy"))
        self.btn_copy_hex.setToolTip(tr("Copy HEX color to clipboard"))
        self.lbl_eyedropper_hint.setText(tr("Click image in eyedropper mode to copy HEX"))
        self.lbl_exif_section.setText(tr("EXIF & Metadata"))
        self.metadata_table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        if self._last_pixel is None:
            self.lbl_coords.setText(tr("Pos: —"))
        if self._last_filepath or self._last_metadata:
            self._populate_metadata_table()
