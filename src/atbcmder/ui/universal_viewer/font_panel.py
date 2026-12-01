"""FontPanel — Native font previewer for TTF, OTF, WOFF, WOFF2, and TTC files."""
from __future__ import annotations

import logging
import os
import stat
import warnings
from typing import Optional

from PySide6.QtCore import QByteArray, QEvent
from PySide6.QtGui import QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import (
    QApplication,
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
from atbcmder.core.theme_manager import ThemeManager
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .font_woff import WoffError, woff_to_sfnt
from atbcmder.core.theme_metrics import font_px, insets, space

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
    #: Largest font file read into memory for WOFF conversion.
    MAX_FONT_BYTES: int = 64 * 1024 * 1024

    CAPABILITIES = ViewerCapabilities.ZOOM

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FontPanel")

        self._font_id: int = -1
        self._font_family: str = ""
        # (extension, size in bytes, file name, style names) of the loaded font
        self._font_info: tuple[str, int, str, list[str]] | None = None
        self._waterfall_labels: list[tuple[int, QLabel]] = []
        self._waterfall_rows: list[QFrame] = []
        self._waterfall_tags: list[QLabel] = []
        self._updating_theme: bool = False
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self) -> None:
        """Apply theme-aware colors across font header, alpha card, and waterfall rows."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                err_bg, err_border, err_fg = "#3b1d20", "#7f2f35", "#ffb4ab"
                header_bg, header_border = "#25272b", "#3a3d42"
                title_fg, secondary_fg, body_fg = "#f2f2f7", "#a7a7ad", "#e5e5ea"
                canvas_bg = "#1c222b"
                card_bg, card_border = "#232a35", "#3d4b60"
                row_border, tag_fg = "#30363d", "#98989d"
            else:
                err_bg, err_border, err_fg = "#ffebe9", "#ff8182", "#cf222e"
                header_bg, header_border = "#f6f8fa", "#d0d7de"
                title_fg, secondary_fg, body_fg = "#1f2328", "#57606a", "#24292e"
                canvas_bg = "#ffffff"
                card_bg, card_border = "#f6f8fa", "#d0d7de"
                row_border, tag_fg = "#f0f2f4", "#8c959f"

            self.error_banner.setStyleSheet(
                f"QFrame#FontErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.header_frame.setStyleSheet(
                f"QFrame#FontHeaderFrame {{ background-color: {header_bg}; border-bottom: 1px solid {header_border}; padding: 12px; }}"
            )
            self.font_title_label.setStyleSheet(
                f"font-size: {font_px('title1')}px; font-weight: 700; color: {title_fg}; background: transparent;"
            )
            self.font_info_label.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('footnote')}px; background: transparent;"
            )
            self.input_lbl.setStyleSheet(
                f"font-size: {font_px('footnote')}px; font-weight: 600; color: {secondary_fg}; background: transparent;"
            )
            self.scroll_area.setStyleSheet(f"QScrollArea {{ border: none; background-color: {canvas_bg}; }}")
            self.scroll_content.setStyleSheet(f"background-color: {canvas_bg};")
            self.alpha_card.setStyleSheet(
                f"QFrame#FontAlphaCard {{ background-color: {card_bg}; border: 1px solid {card_border}; border-radius: 6px; padding: 12px; }}"
            )
            self.ac_title.setStyleSheet(
                f"font-size: {font_px('caption')}px; font-weight: 700; color: {secondary_fg}; letter-spacing: 0.5px; background: transparent;"
            )
            for lbl in (self.alpha_upper, self.alpha_lower, self.alpha_num):
                lbl.setStyleSheet(f"color: {body_fg}; background: transparent;")
            for row_frame in self._waterfall_rows:
                row_frame.setStyleSheet(
                    f"QFrame#FontWaterfallRow {{ border-bottom: 1px solid {row_border}; padding-bottom: 8px; }}"
                )
            for tag_lbl in self._waterfall_tags:
                tag_lbl.setStyleSheet(
                    f"color: {tag_fg}; font-size: {font_px('caption')}px; font-weight: 600; background: transparent;"
                )
            for _, text_lbl in self._waterfall_labels:
                text_lbl.setStyleSheet(f"color: {title_fg}; background: transparent;")
        finally:
            self._updating_theme = False

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

    def _disconnect_theme_signal(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def closeEvent(self, event) -> None:
        self._disconnect_theme_signal()
        super().closeEvent(event)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("FontErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Font Info Header Card
        self.header_frame = QFrame(self)
        self.header_frame.setObjectName("FontHeaderFrame")
        hf_layout = QVBoxLayout(self.header_frame)
        hf_layout.setContentsMargins(*insets("xl", "lg"))
        hf_layout.setSpacing(space("xs"))

        self.font_title_label = QLabel(tr("No Font Loaded"), self.header_frame)
        hf_layout.addWidget(self.font_title_label)

        self.font_info_label = QLabel("", self.header_frame)
        hf_layout.addWidget(self.font_info_label)

        # Custom text input row
        input_row = QHBoxLayout()
        input_row.setContentsMargins(*insets("none", "md", "none", "none"))
        input_row.setSpacing(space("md"))

        self.input_lbl = QLabel(tr("Preview Text:"), self.header_frame)
        input_row.addWidget(self.input_lbl)

        self.preview_input = QLineEdit(self.header_frame)
        self.preview_input.setPlaceholderText(tr("Type here to preview custom text..."))
        self.preview_input.setText(DEFAULT_PREVIEW_TEXT)
        self.preview_input.setClearButtonEnabled(True)
        input_row.addWidget(self.preview_input, 1)

        self.btn_reset_text = QPushButton(tr("Reset"), self.header_frame)
        input_row.addWidget(self.btn_reset_text)

        hf_layout.addLayout(input_row)
        layout.addWidget(self.header_frame)

        # 3. Waterfall Scroll Area
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)

        self.scroll_content = QWidget(self.scroll_area)
        self.waterfall_layout = QVBoxLayout(self.scroll_content)
        self.waterfall_layout.setContentsMargins(*insets("xxl", "window"))
        self.waterfall_layout.setSpacing(space("xl"))

        self._build_waterfall_widgets()

        self.scroll_area.setWidget(self.scroll_content)
        layout.addWidget(self.scroll_area, 1)
        self._apply_theme()

    def _build_waterfall_widgets(self) -> None:
        # Standard Alphabet Card
        self.alpha_card = QFrame(self.scroll_content)
        self.alpha_card.setObjectName("FontAlphaCard")
        ac_layout = QVBoxLayout(self.alpha_card)
        ac_layout.setContentsMargins(*insets("lg", "md"))
        ac_layout.setSpacing(space("sm"))

        self.ac_title = QLabel(tr("GLYPH OVERVIEW"), self.alpha_card)
        ac_layout.addWidget(self.ac_title)

        self.alpha_upper = QLabel("ABCDEFGHIJKLMNOPQRSTUVWXYZ", self.alpha_card)
        self.alpha_lower = QLabel("abcdefghijklmnopqrstuvwxyz", self.alpha_card)
        self.alpha_num = QLabel("0123456789 !@#$%^&*()_+-=[]{}|;':\",./<>?", self.alpha_card)

        for lbl in (self.alpha_upper, self.alpha_lower, self.alpha_num):
            ac_layout.addWidget(lbl)

        self.waterfall_layout.addWidget(self.alpha_card)

        # Waterfall sizes
        self._waterfall_labels.clear()
        self._waterfall_rows.clear()
        self._waterfall_tags.clear()
        for size in WATERFALL_SIZES:
            row_frame = QFrame(self.scroll_content)
            row_frame.setObjectName("FontWaterfallRow")
            r_layout = QVBoxLayout(row_frame)
            r_layout.setContentsMargins(*insets("none", "xs"))
            r_layout.setSpacing(space("xs"))

            tag_lbl = QLabel(f"{size} pt", row_frame)
            r_layout.addWidget(tag_lbl)

            text_lbl = QLabel(DEFAULT_PREVIEW_TEXT, row_frame)
            text_lbl.setWordWrap(True)
            r_layout.addWidget(text_lbl)

            self.waterfall_layout.addWidget(row_frame)
            self._waterfall_rows.append(row_frame)
            self._waterfall_tags.append(tag_lbl)
            self._waterfall_labels.append((size, text_lbl))

        self.waterfall_layout.addStretch(1)

    def _connect_signals(self) -> None:
        self.preview_input.textChanged.connect(self._update_preview_text)
        self.btn_reset_text.clicked.connect(lambda: self.preview_input.setText(DEFAULT_PREVIEW_TEXT))
        self._connect_theme_signal()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _update_preview_text(self, text: str) -> None:
        display_text = text if text else DEFAULT_PREVIEW_TEXT
        for _, lbl in self._waterfall_labels:
            lbl.setText(display_text)

    def load(self, filepath: str) -> None:
        self.cleanup()
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()

        try:
            st = os.stat(filepath)
        except OSError:
            self._show_error(tr("Font file is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._show_error(tr("Font file is empty or missing."))
            return

        file_size = st.st_size
        ext = os.path.splitext(filepath)[1].upper().replace(".", "")

        font_id = self._register_font(filepath)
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

    def _register_font(self, filepath: str) -> int:
        """Register the font with Qt; WOFF 1.0 is unpacked in memory first."""
        if filepath.lower().endswith(".woff"):
            try:
                with open(filepath, "rb") as fh:
                    raw = fh.read(self.MAX_FONT_BYTES + 1)
                if len(raw) > self.MAX_FONT_BYTES:
                    return -1
                return QFontDatabase.addApplicationFontFromData(QByteArray(woff_to_sfnt(raw)))
            except (OSError, WoffError) as exc:
                _log.debug("WOFF conversion failed for %s: %s", filepath, exc)
                return -1
        return QFontDatabase.addApplicationFont(filepath)

    def _sync_waterfall_tags(self) -> None:
        """Keep the "N pt" captions equal to the size each sample is drawn at."""
        for tag, (_size, lbl) in zip(self._waterfall_tags, self._waterfall_labels, strict=False):
            tag.setText(f"{lbl.font().pointSize()} pt")

    def show_search_bar(self) -> None:
        self.preview_input.setFocus()
        self.preview_input.selectAll()

    def zoom_in(self) -> None:
        for _size, lbl in self._waterfall_labels:
            font = lbl.font()
            font.setPointSize(min(96, font.pointSize() + 2))
            lbl.setFont(font)
        self._sync_waterfall_tags()

    def zoom_out(self) -> None:
        for _size, lbl in self._waterfall_labels:
            font = lbl.font()
            font.setPointSize(max(8, font.pointSize() - 2))
            lbl.setFont(font)
        self._sync_waterfall_tags()

    def reset_zoom(self) -> None:
        if self._font_family:
            for size, lbl in self._waterfall_labels:
                lbl.setFont(QFont(self._font_family, size))
        self._sync_waterfall_tags()

    def cleanup(self) -> None:
        super().cleanup()
        self._disconnect_theme_signal()
        if self._font_id >= 0:
            try:
                QFontDatabase.removeApplicationFont(self._font_id)
            except Exception as exc:  # Font already unregistered.
                _log.debug("Failed to remove application font %s: %s", self._font_id, exc)
            self._font_id = -1
            self._font_family = ""

        # Drop every QFont that still names the unregistered family.
        default_font = self.font()
        for lbl in (self.alpha_upper, self.alpha_lower, self.alpha_num):
            lbl.setFont(default_font)
        for size, lbl in self._waterfall_labels:
            sized = QFont(default_font)
            sized.setPointSize(size)
            lbl.setFont(sized)
        self._sync_waterfall_tags()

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
