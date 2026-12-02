"""Privacy-safe Export / Format Conversion dialog and EXIF Metadata Inspector."""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import safe_tr, tr
from ..core.image_metadata import (
    extract_categorized_metadata,
    extract_image_metadata,
    format_file_size,
    has_exif_metadata,
)
from ..core.jpeg_metadata import transplant_metadata
from ..core.theme_metrics import font_px, insets, space
from ..utils.atomic_write import atomic_write_bytes

_log = logging.getLogger(__name__)

# (display label, canonical format key, file extension, supports quality slider)
EXPORT_FORMATS: tuple[tuple[str, str, str, bool], ...] = (
    ("PNG", "PNG", ".png", False),
    ("JPEG", "JPEG", ".jpg", True),
    ("WebP", "WEBP", ".webp", True),
    ("TIFF", "TIFF", ".tiff", False),
)

_EXT_TO_FORMAT: dict[str, str] = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".jfif": "JPEG",
    ".webp": "WEBP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
}


def _qt_format_name(fmt: str) -> str:
    upper = fmt.strip().upper()
    if upper == "JPEG":
        return "JPG"
    return upper


def _flatten_alpha(image: QImage, background: QColor) -> QImage:
    """Composite an image with alpha onto a solid RGB32 background."""
    if not image.hasAlphaChannel():
        return image
    flat = QImage(image.size(), QImage.Format.Format_RGB32)
    flat.fill(background)
    painter = QPainter(flat)
    painter.drawImage(0, 0, image)
    painter.end()
    return flat


def encode_image_bytes(
    image: QImage,
    fmt: str,
    *,
    quality: int = 90,
    strip_metadata: bool = True,
    background_color: QColor | None = None,
    source_filepath: str = "",
) -> bytes:
    """Encode *image* into *fmt* ('PNG', 'JPEG', 'WEBP', 'TIFF') bytes.

    - Flattens alpha onto *background_color* (default white) for JPEG.
    - When *strip_metadata* is True, guarantees clean pixels with no EXIF,
      GPS, or embedded thumbnail bytes.
    - When *strip_metadata* is False and saving JPEG from a JPEG source,
      preserves EXIF/ICC via ``transplant_metadata`` while stripping any stale
      IFD1 thumbnail and updating orientation/dimensions.
    """
    if image.isNull():
        return b""

    fmt_upper = fmt.strip().upper()
    if fmt_upper == "JPG":
        fmt_upper = "JPEG"

    out_image = image
    if fmt_upper == "JPEG" and image.hasAlphaChannel():
        bg = background_color if (background_color is not None and background_color.isValid()) else QColor(Qt.GlobalColor.white)
        out_image = _flatten_alpha(image, bg)

    qt_fmt = _qt_format_name(fmt_upper)
    qt_quality = max(1, min(100, int(quality))) if fmt_upper in ("JPEG", "WEBP") else -1

    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    ok = out_image.save(buf, qt_fmt, qt_quality)
    buf.close()
    if not ok or data.isEmpty():
        return b""

    payload = bytes(data)
    if not strip_metadata and fmt_upper == "JPEG" and source_filepath:
        if os.path.splitext(source_filepath)[1].lower() in (".jpg", ".jpeg"):
            try:
                with open(source_filepath, "rb") as f:
                    original = f.read()
                payload = transplant_metadata(original, payload)
            except OSError as exc:
                _log.warning("Could not preserve JPEG metadata from %s: %s", source_filepath, exc)

    return payload


def _section_label(section_key: str) -> str:
    """Static tr() mapping for metadata section titles so sync_catalogs extracts every key."""
    return {
        "File & Dimensions": tr("File & Dimensions"),
        "Camera & Lens": tr("Camera & Lens"),
        "Exposure": tr("Exposure"),
        "GPS Location": tr("GPS Location"),
        "Other Metadata": tr("Other Metadata"),
    }.get(section_key, section_key)


class ImageExportDialog(QDialog):
    """Privacy-safe image export and format conversion dialog."""

    def __init__(
        self,
        image: QImage,
        source_filepath: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._image = image
        self._source_filepath = source_filepath
        self.background_color = QColor(Qt.GlobalColor.white)
        self.exported_path: str = ""
        self._estimated_bytes: int = 0

        self.setWindowTitle(tr("Export Image"))
        self.setMinimumWidth(400)

        self._estimate_timer = QTimer(self)
        self._estimate_timer.setSingleShot(True)
        self._estimate_timer.setInterval(80)
        self._estimate_timer.timeout.connect(self.update_size_estimate)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        form = QFormLayout()
        form.setSpacing(space("sm"))

        # Format selector
        self._lbl_format = QLabel(tr("Format:"))
        self.combo_format = QComboBox(self)
        for label, key, _ext, _lossy in EXPORT_FORMATS:
            self.combo_format.addItem(label, key)

        src_ext = os.path.splitext(source_filepath)[1].lower() if source_filepath else ""
        default_fmt = _EXT_TO_FORMAT.get(src_ext, "PNG")
        for i in range(self.combo_format.count()):
            if self.combo_format.itemData(i) == default_fmt:
                self.combo_format.setCurrentIndex(i)
                break
        self.combo_format.currentIndexChanged.connect(self._on_format_changed)
        form.addRow(self._lbl_format, self.combo_format)

        # Quality slider (enabled for lossy formats JPEG / WebP)
        self._lbl_quality_caption = QLabel(tr("Quality:"))
        quality_widget = QWidget(self)
        quality_layout = QHBoxLayout(quality_widget)
        quality_layout.setContentsMargins(0, 0, 0, 0)
        quality_layout.setSpacing(space("sm"))
        self.slider_quality = QSlider(Qt.Orientation.Horizontal, quality_widget)
        self.slider_quality.setRange(1, 100)
        self.slider_quality.setValue(90)
        self.slider_quality.valueChanged.connect(self._on_quality_changed)
        self._lbl_quality_val = QLabel("90%", quality_widget)
        self._lbl_quality_val.setFixedWidth(40)
        self._lbl_quality_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        quality_layout.addWidget(self.slider_quality, stretch=1)
        quality_layout.addWidget(self._lbl_quality_val)
        self._quality_widget = quality_widget
        form.addRow(self._lbl_quality_caption, quality_widget)

        # Background fill color picker (for flattening alpha to JPEG)
        self._lbl_bg_caption = QLabel(tr("Background Fill:"))
        bg_widget = QWidget(self)
        bg_layout = QHBoxLayout(bg_widget)
        bg_layout.setContentsMargins(0, 0, 0, 0)
        bg_layout.setSpacing(space("xs"))

        self._btn_bg_white = QPushButton(tr("White"), bg_widget)
        self._btn_bg_white.clicked.connect(lambda: self.set_background_color(QColor("#FFFFFF")))
        self._btn_bg_black = QPushButton(tr("Black"), bg_widget)
        self._btn_bg_black.clicked.connect(lambda: self.set_background_color(QColor("#000000")))
        self._btn_bg_custom = QPushButton(tr("Custom…"), bg_widget)
        self._btn_bg_custom.clicked.connect(self._pick_background_color)
        self._bg_swatch = QLabel(bg_widget)
        self._bg_swatch.setFixedSize(22, 22)
        bg_layout.addWidget(self._bg_swatch)
        bg_layout.addWidget(self._btn_bg_white)
        bg_layout.addWidget(self._btn_bg_black)
        bg_layout.addWidget(self._btn_bg_custom)
        bg_layout.addStretch(1)
        self._bg_widget = bg_widget
        form.addRow(self._lbl_bg_caption, bg_widget)

        # Estimated size row
        self._lbl_est_caption = QLabel(tr("Estimated Size:"))
        self.lbl_estimated_size = QLabel("—", self)
        self.lbl_estimated_size.setStyleSheet(f"font-weight: 600; font-size: {font_px('body')}px;")
        form.addRow(self._lbl_est_caption, self.lbl_estimated_size)

        layout.addLayout(form)

        # Privacy metadata strip toggle (default checked for safety)
        self.chk_strip_metadata = QCheckBox(tr("Strip EXIF, GPS & thumbnail metadata"), self)
        self.chk_strip_metadata.setChecked(True)
        self.chk_strip_metadata.toggled.connect(self._schedule_estimate)
        layout.addWidget(self.chk_strip_metadata)

        self._lbl_privacy_hint = QLabel(
            tr("Recommended when sharing images online. Uncheck to keep camera EXIF (embedded thumbnails are always scrubbed).")
        )
        self._lbl_privacy_hint.setWordWrap(True)
        self._lbl_privacy_hint.setStyleSheet(f"color: gray; font-size: {font_px('caption')}px;")
        layout.addWidget(self._lbl_privacy_hint)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton(tr("Cancel"), self)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_export = QPushButton(tr("Export…"), self)
        self.btn_export.setDefault(True)
        self.btn_export.clicked.connect(self._on_export_clicked)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_export)
        layout.addLayout(btn_row)

        self._update_bg_swatch()
        self._sync_format_controls()
        self.update_size_estimate()

    # ── State accessors ───────────────────────────────────────────────────────

    def selected_format(self) -> str:
        return str(self.combo_format.currentData() or "PNG")

    def selected_extension(self) -> str:
        fmt = self.selected_format()
        for _label, key, ext, _lossy in EXPORT_FORMATS:
            if key == fmt:
                return ext
        return ".png"

    def is_lossy_format(self) -> bool:
        fmt = self.selected_format()
        for _label, key, _ext, lossy in EXPORT_FORMATS:
            if key == fmt:
                return lossy
        return False

    @property
    def estimated_bytes(self) -> int:
        return self._estimated_bytes

    def set_background_color(self, color: QColor) -> None:
        if color.isValid():
            self.background_color = QColor(color)
            self._update_bg_swatch()
            self._schedule_estimate()

    # ── Slots & helpers ───────────────────────────────────────────────────────

    def _update_bg_swatch(self) -> None:
        self._bg_swatch.setStyleSheet(
            f"background-color: {self.background_color.name()}; border: 1px solid #999; border-radius: 3px;"
        )
        self._bg_swatch.setToolTip(self.background_color.name())

    def _pick_background_color(self) -> None:
        col = QColorDialog.getColor(self.background_color, self, tr("Choose Background Color"))
        if col.isValid():
            self.set_background_color(col)

    def _sync_format_controls(self) -> None:
        lossy = self.is_lossy_format()
        self.slider_quality.setEnabled(lossy)
        self._lbl_quality_caption.setEnabled(lossy)
        self._lbl_quality_val.setEnabled(lossy)
        self._quality_widget.setVisible(lossy)
        self._lbl_quality_caption.setVisible(lossy)

        is_jpeg = self.selected_format() == "JPEG"
        self._bg_widget.setEnabled(is_jpeg)
        self._lbl_bg_caption.setEnabled(is_jpeg)
        self._bg_widget.setVisible(is_jpeg)
        self._lbl_bg_caption.setVisible(is_jpeg)

    def _on_format_changed(self, _index: int) -> None:
        self._sync_format_controls()
        self._schedule_estimate()

    def _on_quality_changed(self, value: int) -> None:
        self._lbl_quality_val.setText(f"{value}%")
        self._schedule_estimate()

    def _schedule_estimate(self) -> None:
        self._estimate_timer.start()

    def encode_current(self) -> bytes:
        """Encode the image using the currently selected dialog options."""
        return encode_image_bytes(
            self._image,
            self.selected_format(),
            quality=self.slider_quality.value(),
            strip_metadata=self.chk_strip_metadata.isChecked(),
            background_color=self.background_color,
            source_filepath=self._source_filepath,
        )

    def update_size_estimate(self) -> int:
        """Compute and display the estimated encoded file size immediately."""
        self._estimate_timer.stop()
        payload = self.encode_current()
        self._estimated_bytes = len(payload)
        if self._estimated_bytes > 0:
            self.lbl_estimated_size.setText(
                f"{format_file_size(self._estimated_bytes)} ({self._estimated_bytes:,} B)"
            )
        else:
            self.lbl_estimated_size.setText("—")
        return self._estimated_bytes

    def suggested_filepath(self) -> str:
        ext = self.selected_extension()
        if self._source_filepath:
            stem = os.path.splitext(self._source_filepath)[0]
            return f"{stem}_export{ext}"
        return f"image{ext}"

    def export_to_path(self, path: str) -> bool:
        """Encode and atomically write the exported image to *path*."""
        payload = self.encode_current()
        if not payload:
            QMessageBox.critical(
                self,
                tr("Export Error"),
                safe_tr("Cannot encode the image as %s.", self.selected_format()),
            )
            return False
        try:
            atomic_write_bytes(path, payload)
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("Export Error"),
                safe_tr("Failed to save file '%s':\n%s", path, str(exc)),
            )
            return False
        self.exported_path = path
        return True

    def _on_export_clicked(self) -> None:
        fmt_label = self.combo_format.currentText()
        ext = self.selected_extension()
        file_filter = f"{fmt_label} (*{ext})"
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Image"),
            self.suggested_filepath(),
            file_filter,
        )
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path = path + ext
        if self.export_to_path(path):
            self.accept()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Export Image"))
        self._lbl_format.setText(tr("Format:"))
        self._lbl_quality_caption.setText(tr("Quality:"))
        self._lbl_bg_caption.setText(tr("Background Fill:"))
        self._btn_bg_white.setText(tr("White"))
        self._btn_bg_black.setText(tr("Black"))
        self._btn_bg_custom.setText(tr("Custom…"))
        self._lbl_est_caption.setText(tr("Estimated Size:"))
        self.chk_strip_metadata.setText(tr("Strip EXIF, GPS & thumbnail metadata"))
        self._lbl_privacy_hint.setText(
            tr("Recommended when sharing images online. Uncheck to keep camera EXIF (embedded thumbnails are always scrubbed).")
        )
        self.btn_cancel.setText(tr("Cancel"))
        self.btn_export.setText(tr("Export…"))


class ExifInspectorDialog(QDialog):
    """Structured EXIF / GPS / Image Metadata Inspector dialog."""

    def __init__(
        self,
        filepath: str,
        *,
        image: QImage | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._filepath = filepath
        w = image.width() if (image is not None and not image.isNull()) else None
        h = image.height() if (image is not None and not image.isNull()) else None
        self.metadata = extract_image_metadata(filepath, width=w, height=h)
        self.sections = extract_categorized_metadata(filepath, width=w, height=h)

        self.setWindowTitle(tr("EXIF & Image Metadata"))
        self.resize(440, 500)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("sm"))

        self._lbl_status = QLabel(self)
        self._lbl_status.setWordWrap(True)
        layout.addWidget(self._lbl_status)

        self.table = QTableWidget(self)
        self.table.setColumnCount(2)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, stretch=1)

        btn_row = QHBoxLayout()
        self.btn_copy = QPushButton(tr("Copy All"), self)
        self.btn_copy.clicked.connect(self._copy_all)
        self.btn_close = QPushButton(tr("Close"), self)
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_copy)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

        self._populate()

    def _populate(self) -> None:
        self.table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        if has_exif_metadata(self.metadata):
            self._lbl_status.setText(
                safe_tr("Showing %d metadata fields.", len(self.metadata))
            )
        else:
            self._lbl_status.setText(
                tr("No EXIF metadata found; showing basic image properties.")
            )

        rows: list[tuple[bool, str, str]] = []
        for section_key, entries in self.sections:
            rows.append((True, _section_label(section_key), ""))
            for k, v in entries:
                rows.append((False, k, v))

        self.table.setRowCount(len(rows))
        for r_idx, (is_header, key, val) in enumerate(rows):
            if is_header:
                header_item = QTableWidgetItem(key)
                font = header_item.font()
                font.setBold(True)
                header_item.setFont(font)
                header_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table.setItem(r_idx, 0, header_item)
                blank = QTableWidgetItem("")
                blank.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table.setItem(r_idx, 1, blank)
                self.table.setSpan(r_idx, 0, 1, 2)
            else:
                self.table.setSpan(r_idx, 0, 1, 1)
                self.table.setItem(r_idx, 0, QTableWidgetItem(key))
                self.table.setItem(r_idx, 1, QTableWidgetItem(val))

    def _copy_all(self) -> None:
        lines = [f"{k}: {v}" for k, v in self.metadata.items()]
        QApplication.clipboard().setText("\n".join(lines))

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("EXIF & Image Metadata"))
        self.btn_copy.setText(tr("Copy All"))
        self.btn_close.setText(tr("Close"))
        self._populate()
