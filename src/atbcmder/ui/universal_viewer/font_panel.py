"""FontPanel — Native font previewer for TTF, OTF, WOFF, WOFF2, and TTC files."""
from __future__ import annotations

import logging
import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from .base_panel import BaseViewerPanel

_log = logging.getLogger(__name__)

DEFAULT_PREVIEW_TEXT = "The quick brown fox jumps over the lazy dog 1234567890 敏捷的棕狐跃过懒狗"
WATERFALL_SIZES = [12, 16, 20, 24, 32, 48, 64]


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    for unit in ["KB", "MB", "GB"]:
        size_bytes /= 1024.0
        if size_bytes < 1024.0 or unit == "GB":
            return f"{size_bytes:.1f} {unit}"
    return f"{size_bytes:.1f} TB"


class FontPanel(BaseViewerPanel):
    """Panel providing live typography preview, waterfalls, and glyph sets for font files."""

    SUPPORTED_EXTENSIONS = frozenset({".ttf", ".otf", ".woff", ".woff2", ".ttc"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FontPanel")

        self._font_id: int = -1
        self._font_family: str = ""
        # (extension, size in bytes, file name, style names) of the loaded font
        self._font_info: tuple[str, int, str, list[str]] | None = None
        self._waterfall_labels: list[tuple[int, QLabel]] = []

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("FontErrorBanner")
        self.error_banner.setStyleSheet("background-color: #ffebe9; border-bottom: 1px solid #ff8182;")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(12, 6, 12, 6)
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #cf222e; font-weight: 500;")
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Font Info Header Card
        header_frame = QFrame(self)
        header_frame.setStyleSheet("background-color: #f6f8fa; border-bottom: 1px solid #d0d7de; padding: 12px;")
        hf_layout = QVBoxLayout(header_frame)
        hf_layout.setContentsMargins(16, 12, 16, 12)
        hf_layout.setSpacing(4)

        self.font_title_label = QLabel(tr("No Font Loaded"), header_frame)
        self.font_title_label.setStyleSheet("font-size: 20px; font-weight: 700; color: #1f2328;")
        hf_layout.addWidget(self.font_title_label)

        self.font_info_label = QLabel("", header_frame)
        self.font_info_label.setStyleSheet("color: #57606a; font-size: 12px;")
        hf_layout.addWidget(self.font_info_label)

        # Custom text input row
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 8, 0, 0)
        input_row.setSpacing(8)

        self.input_lbl = QLabel(tr("Preview Text:"), header_frame)
        self.input_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #57606a;")
        input_row.addWidget(self.input_lbl)

        self.preview_input = QLineEdit(header_frame)
        self.preview_input.setText(DEFAULT_PREVIEW_TEXT)
        self.preview_input.setClearButtonEnabled(True)
        input_row.addWidget(self.preview_input, 1)

        self.btn_reset_text = QPushButton(tr("Reset"), header_frame)
        input_row.addWidget(self.btn_reset_text)

        hf_layout.addLayout(input_row)
        layout.addWidget(header_frame)

        # 3. Waterfall Scroll Area
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("QScrollArea { border: none; background-color: #ffffff; }")

        self.scroll_content = QWidget(self.scroll_area)
        self.scroll_content.setStyleSheet("background-color: #ffffff;")
        self.waterfall_layout = QVBoxLayout(self.scroll_content)
        self.waterfall_layout.setContentsMargins(24, 20, 24, 20)
        self.waterfall_layout.setSpacing(18)

        self._build_waterfall_widgets()

        self.scroll_area.setWidget(self.scroll_content)
        layout.addWidget(self.scroll_area, 1)

    def _build_waterfall_widgets(self) -> None:
        # Standard Alphabet Card
        alpha_card = QFrame(self.scroll_content)
        alpha_card.setStyleSheet("background-color: #f6f8fa; border: 1px solid #d0d7de; border-radius: 6px; padding: 12px;")
        ac_layout = QVBoxLayout(alpha_card)
        ac_layout.setContentsMargins(12, 10, 12, 10)
        ac_layout.setSpacing(6)

        self.ac_title = QLabel(tr("GLYPH OVERVIEW"), alpha_card)
        self.ac_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #57606a; letter-spacing: 0.5px;")
        ac_layout.addWidget(self.ac_title)

        self.alpha_upper = QLabel("ABCDEFGHIJKLMNOPQRSTUVWXYZ", alpha_card)
        self.alpha_lower = QLabel("abcdefghijklmnopqrstuvwxyz", alpha_card)
        self.alpha_num = QLabel("0123456789 !@#$%^&*()_+-=[]{}|;':\",./<>?", alpha_card)

        for lbl in (self.alpha_upper, self.alpha_lower, self.alpha_num):
            lbl.setStyleSheet("color: #24292e;")
            ac_layout.addWidget(lbl)

        self.waterfall_layout.addWidget(alpha_card)

        # Waterfall sizes
        self._waterfall_labels.clear()
        for size in WATERFALL_SIZES:
            row_frame = QFrame(self.scroll_content)
            row_frame.setStyleSheet("border-bottom: 1px solid #f0f2f4; padding-bottom: 8px;")
            r_layout = QVBoxLayout(row_frame)
            r_layout.setContentsMargins(0, 4, 0, 4)
            r_layout.setSpacing(4)

            tag_lbl = QLabel(f"{size} pt", row_frame)
            tag_lbl.setStyleSheet("color: #8c959f; font-size: 11px; font-weight: 600;")
            r_layout.addWidget(tag_lbl)

            text_lbl = QLabel(DEFAULT_PREVIEW_TEXT, row_frame)
            text_lbl.setWordWrap(True)
            text_lbl.setStyleSheet("color: #1f2328;")
            r_layout.addWidget(text_lbl)

            self.waterfall_layout.addWidget(row_frame)
            self._waterfall_labels.append((size, text_lbl))

        self.waterfall_layout.addStretch(1)

    def _connect_signals(self) -> None:
        self.preview_input.textChanged.connect(self._update_preview_text)
        self.btn_reset_text.clicked.connect(lambda: self.preview_input.setText(DEFAULT_PREVIEW_TEXT))

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _update_preview_text(self, text: str) -> None:
        display_text = text if text else DEFAULT_PREVIEW_TEXT
        for _, lbl in self._waterfall_labels:
            lbl.setText(display_text)

    def load(self, filepath: str) -> None:
        self.cleanup()
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("Font file is empty or missing."))
            return

        file_size = os.path.getsize(filepath)
        ext = os.path.splitext(filepath)[1].upper().replace(".", "")

        font_id = QFontDatabase.addApplicationFont(filepath)
        if font_id < 0:
            self._show_error(tr("Failed to load font from file."))
            return

        self._font_id = font_id
        families = QFontDatabase.applicationFontFamilies(font_id)
        if not families:
            self._show_error(tr("Font does not contain any valid family names."))
            return

        family_name = families[0]
        self._font_family = family_name

        self.font_title_label.setText(family_name)
        styles = list(QFontDatabase.styles(family_name))
        self._font_info = (ext, file_size, os.path.basename(filepath), styles)
        self._render_font_info()

        # Apply custom font to glyph overview labels
        overview_font = QFont(family_name, 16)
        self.alpha_upper.setFont(overview_font)
        self.alpha_lower.setFont(overview_font)
        self.alpha_num.setFont(overview_font)

        # Apply to waterfall labels
        for size, lbl in self._waterfall_labels:
            wf_font = QFont(family_name, size)
            lbl.setFont(wf_font)

    def show_search_bar(self) -> None:
        self.preview_input.setFocus()
        self.preview_input.selectAll()

    def zoom_in(self) -> None:
        for size, lbl in self._waterfall_labels:
            font = lbl.font()
            font.setPointSize(min(96, font.pointSize() + 2))
            lbl.setFont(font)

    def zoom_out(self) -> None:
        for size, lbl in self._waterfall_labels:
            font = lbl.font()
            font.setPointSize(max(8, font.pointSize() - 2))
            lbl.setFont(font)

    def reset_zoom(self) -> None:
        if self._font_family:
            for size, lbl in self._waterfall_labels:
                lbl.setFont(QFont(self._font_family, size))

    def cleanup(self) -> None:
        if self._font_id >= 0:
            try:
                QFontDatabase.removeApplicationFont(self._font_id)
            except Exception:
                pass
            self._font_id = -1
            self._font_family = ""

        self.font_title_label.setText(tr("No Font Loaded"))
        self._font_info = None
        self.font_info_label.setText("")

    def _render_font_info(self) -> None:
        """Render the "EXT • size • name • Styles: …" line for the loaded font."""
        if self._font_info is None:
            return
        ext, file_size, name, styles = self._font_info
        styles_str = f" • {safe_tr('Styles: %s', ', '.join(styles[:4]))}" if styles else ""
        self.font_info_label.setText(f"{ext} • {_format_size(file_size)} • {name}{styles_str}")

    def retranslate_ui(self) -> None:
        self.btn_reset_text.setText(tr("Reset"))
        self.preview_input.setPlaceholderText(tr("Type here to preview custom text..."))
        self.input_lbl.setText(tr("Preview Text:"))
        self.ac_title.setText(tr("GLYPH OVERVIEW"))
        if self._font_id < 0:
            self.font_title_label.setText(tr("No Font Loaded"))
        self._render_font_info()
