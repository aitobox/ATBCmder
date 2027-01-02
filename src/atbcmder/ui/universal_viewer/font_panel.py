"""FontPanel — Native font previewer for TTF, OTF, WOFF, WOFF2, and TTC files with
multi-family/style selectors, variable font axes, OpenType features, sample texts in many
scripts, real Unicode glyph grid with block jump, NoFontMerging fallback check, OpenType
metadata table, and a comparison with a second font.
"""
from __future__ import annotations

import logging
import os
import stat
from typing import Optional

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF, QRawFont, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .font_compare import FontCompareView
from .font_helpers import (
    OPENTYPE_FEATURES,
    FontMetadata,
    VariableAxisInfo,
    build_sfnt,
    describe_codepoint,
    filter_codepoints,
    format_codepoint,
    format_size as _format_size,
    parse_sfnt_metadata,
)
from .font_loader import FontData, FontLoadError, load_error_message, read_font, register_font
from .font_specimens import DEFAULT_PREVIEW_TEXT, KERNING, SPECIMENS
from .panel_job import JobContext, PanelJobSlot
from .unicode_blocks import blocks_of
from .viewer_palette import viewer_palette

_log = logging.getLogger(__name__)

WATERFALL_SIZES = [12, 16, 20, 24, 32, 48, 64]
GLYPHS_PER_PAGE = 256
_AXIS_SLIDER_SCALE = 10
_METADATA_TABLES = ("name", "cmap", "head", "hhea", "maxp", "OS/2", "fvar")
WOFF2_INSTALL_COMMAND = "python -m pip install fonttools brotli"


def _feature_tooltip(tag: str) -> str:
    labels = {
        "liga": tr("Standard Ligatures (liga)"),
        "dlig": tr("Discretionary Ligatures (dlig)"),
        "smcp": tr("Small Caps (smcp)"),
        "tnum": tr("Tabular Figures (tnum)"),
        "zero": tr("Slashed Zero (zero)"),
        "kern": tr("Kerning (kern)"),
    }
    return labels.get(tag, tag)


class FontPanel(BaseViewerPanel):
    """Panel providing live typography preview, waterfalls, variable axes, OpenType features,
    real Unicode glyph grid with metrics, and OpenType metadata for font files.
    """

    SUPPORTED_EXTENSIONS = frozenset({".ttf", ".otf", ".woff", ".woff2", ".ttc"})
    #: Largest font file read into memory for WOFF/WOFF2/SFNT parsing.
    MAX_FONT_BYTES: int = 64 * 1024 * 1024

    CAPABILITIES = ViewerCapabilities.ZOOM

    #: Emitted with ``(codepoint, copied_text)`` whenever a glyph or codepoint is copied.
    glyph_copied = Signal(int, str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FontPanel")

        self.filepath: str = ""
        self._font_id: int = -1
        self._font_family: str = ""
        self._font_families: list[str] = []
        self._font_style: str = ""
        # (extension, size in bytes, file name, style names) of the loaded font
        self._font_info: tuple[str, int, str, list[str]] | None = None
        self._sfnt_bytes: bytes = b""
        self._metadata: Optional[FontMetadata] = None

        self._waterfall_labels: list[tuple[int, QLabel]] = []
        self._waterfall_rows: list[QFrame] = []
        self._waterfall_tags: list[QLabel] = []
        self._zoom_delta: int = 0

        self._no_font_merging: bool = False
        self._feature_states: dict[str, bool] = {tag: default for tag, _desc, default in OPENTYPE_FEATURES}
        self._axis_values: dict[str, float] = {}
        self._axis_controls: dict[str, tuple[QSlider, QLabel, VariableAxisInfo]] = {}

        self._all_codepoints: list[int] = []
        self._filtered_codepoints: list[int] = []
        self._glyph_page: int = 0
        self._selected_codepoint: Optional[int] = None
        self._error_state: Optional[tuple[str, str]] = None

        self._updating_theme: bool = False
        self._job = PanelJobSlot(self)
        self._compare: Optional[FontCompareView] = None

        self._setup_ui()
        self._connect_signals()
        self._apply_theme()
        self.bind_theme(self._on_theme_changed)

    @property
    def is_loading(self) -> bool:
        return self._job.is_running

    def _apply_theme(self) -> None:
        """Apply theme-aware colors across font header, controls, waterfall, glyphs, and metadata."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            pal = viewer_palette()
            accent, on_accent = pal.accent, pal.on_accent
            err_bg, err_border, err_fg = pal.err_bg, pal.err_border, pal.err_fg
            header_bg, header_border = pal.header_bg, pal.header_border
            title_fg, secondary_fg, body_fg = pal.title_fg, pal.secondary_fg, pal.body_fg
            canvas_bg = pal.canvas_bg
            card_bg, card_border = pal.card_bg, pal.card_border
            row_border, tag_fg = pal.row_border, pal.tag_fg
            btn_bg, btn_border, btn_hover = pal.btn_bg, pal.btn_border, pal.btn_hover
            table_alt = pal.table_alt

            btn_qss = (
                f"QPushButton {{ background: {btn_bg}; color: {body_fg}; border: 1px solid {btn_border}; "
                f"border-radius: 5px; padding: 3px 8px; font-size: {font_px('caption')}px; }} "
                f"QPushButton:hover {{ background: {btn_hover}; border-color: {accent}; }} "
                f"QPushButton:checked {{ background: {accent}; color: {on_accent}; border-color: {accent}; }}"
            )
            combo_qss = (
                f"QComboBox {{ background: {btn_bg}; color: {body_fg}; border: 1px solid {btn_border}; "
                f"border-radius: 5px; padding: 2px 8px; font-size: {font_px('caption')}px; }}"
            )

            self.error_banner.setStyleSheet(
                f"QFrame#FontErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.header_frame.setStyleSheet(
                f"QFrame#FontHeaderFrame {{ background-color: {header_bg}; border-bottom: 1px solid {header_border}; padding: 10px; }}"
            )
            self.font_title_label.setStyleSheet(
                f"font-size: {font_px('title1')}px; font-weight: 700; color: {title_fg}; background: transparent;"
            )
            self.font_info_label.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('footnote')}px; background: transparent;"
            )
            for lbl in (self.input_lbl, self.family_lbl, self.style_lbl, self.features_lbl, self.axes_title_lbl):
                lbl.setStyleSheet(
                    f"font-size: {font_px('footnote')}px; font-weight: 600; color: {secondary_fg}; background: transparent;"
                )
            self.family_combo.setStyleSheet(combo_qss)
            self.style_combo.setStyleSheet(combo_qss)

            for btn in (
                self.btn_reset_text,
                self.btn_no_fallback,
                self.btn_reset_axes,
                self.btn_glyph_prev,
                self.btn_glyph_next,
                self.btn_copy_char,
                self.btn_copy_codepoint,
                *self.feature_buttons.values(),
            ):
                btn.setStyleSheet(btn_qss)

            self.variable_axes_frame.setStyleSheet(
                f"QFrame#FontVariableAxesFrame {{ background-color: {card_bg}; border-bottom: 1px solid {header_border}; }}"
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

            self.glyph_tab.setStyleSheet(f"background-color: {canvas_bg}; color: {body_fg};")
            self.glyph_list.setStyleSheet(
                f"QListWidget {{ background-color: {canvas_bg}; color: {title_fg}; border: none; }} "
                f"QListWidget::item {{ background-color: {card_bg}; color: {title_fg}; "
                f"border: 1px solid {card_border}; border-radius: 6px; margin: 3px; }} "
                f"QListWidget::item:hover {{ border-color: {accent}; }} "
                f"QListWidget::item:selected {{ background-color: {accent}; color: {on_accent}; border-color: {accent}; }}"
            )
            self.glyph_inspector_frame.setStyleSheet(
                f"QFrame#FontGlyphInspector {{ background-color: {header_bg}; border-top: 1px solid {header_border}; }}"
            )
            self.glyph_preview_label.setStyleSheet(
                f"color: {title_fg}; background-color: {card_bg}; border: 1px solid {card_border}; "
                "border-radius: 6px; padding: 4px;"
            )
            self.glyph_meta_label.setStyleSheet(
                f"color: {body_fg}; font-size: {font_px('footnote')}px; background: transparent;"
            )
            self.glyph_copy_status.setStyleSheet(
                f"color: {pal.link_fg}; font-size: {font_px('caption')}px; font-weight: 600; background: transparent;"
            )
            self.glyph_count_label.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('caption')}px; background: transparent;"
            )
            self.glyph_page_label.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('caption')}px; background: transparent;"
            )

            if self._compare is not None:
                self._compare.apply_theme()
            self.metadata_table.setStyleSheet(
                f"QTableWidget {{ background-color: {canvas_bg}; alternate-background-color: {table_alt}; "
                f"color: {body_fg}; gridline-color: {row_border}; border: none; }} "
                f"QHeaderView::section {{ background-color: {header_bg}; color: {secondary_fg}; "
                f"border: none; border-bottom: 1px solid {header_border}; padding: 6px; font-weight: 600; }}"
            )
        finally:
            self._updating_theme = False

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error / Warning Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("FontErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        eb_layout.addWidget(self.error_label, 1)
        self.btn_copy_install = QPushButton(tr("Copy"), self.error_banner)
        self.btn_copy_install.setToolTip(WOFF2_INSTALL_COMMAND)
        self.btn_copy_install.hide()
        eb_layout.addWidget(self.btn_copy_install)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Font Info Header Card
        self.header_frame = QFrame(self)
        self.header_frame.setObjectName("FontHeaderFrame")
        hf_layout = QVBoxLayout(self.header_frame)
        hf_layout.setContentsMargins(*insets("xl", "md"))
        hf_layout.setSpacing(space("sm"))

        self.font_title_label = QLabel(tr("No Font Loaded"), self.header_frame)
        hf_layout.addWidget(self.font_title_label)

        self.font_info_label = QLabel("", self.header_frame)
        self.font_info_label.setWordWrap(True)
        hf_layout.addWidget(self.font_info_label)

        # Family, Style, NoFontMerging, and OpenType Feature controls row
        controls_row = QHBoxLayout()
        controls_row.setSpacing(space("sm"))

        self.family_lbl = QLabel(tr("Family:"), self.header_frame)
        controls_row.addWidget(self.family_lbl)
        self.family_combo = QComboBox(self.header_frame)
        self.family_combo.setMinimumWidth(140)
        self.family_combo.setEnabled(False)
        controls_row.addWidget(self.family_combo)

        self.style_lbl = QLabel(tr("Style:"), self.header_frame)
        controls_row.addWidget(self.style_lbl)
        self.style_combo = QComboBox(self.header_frame)
        self.style_combo.setMinimumWidth(110)
        self.style_combo.setEnabled(False)
        controls_row.addWidget(self.style_combo)

        self.btn_no_fallback = QPushButton(tr("No Fallback"), self.header_frame)
        self.btn_no_fallback.setCheckable(True)
        self.btn_no_fallback.setChecked(False)
        self.btn_no_fallback.setToolTip(
            tr("Disable OS font fallback (NoFontMerging) to reveal missing glyphs")
        )
        controls_row.addWidget(self.btn_no_fallback)

        controls_row.addSpacing(space("sm"))
        self.features_lbl = QLabel(tr("OpenType:"), self.header_frame)
        controls_row.addWidget(self.features_lbl)

        self.feature_buttons: dict[str, QPushButton] = {}
        for tag, _desc, default_on in OPENTYPE_FEATURES:
            btn = QPushButton(tag, self.header_frame)
            btn.setCheckable(True)
            btn.setChecked(default_on)
            btn.setToolTip(_feature_tooltip(tag))
            self.feature_buttons[tag] = btn
            controls_row.addWidget(btn)

        controls_row.addStretch(1)
        hf_layout.addLayout(controls_row)

        # Custom preview text input row
        input_row = QHBoxLayout()
        input_row.setContentsMargins(*insets("none", "xs", "none", "none"))
        input_row.setSpacing(space("md"))

        self.input_lbl = QLabel(tr("Preview Text:"), self.header_frame)
        input_row.addWidget(self.input_lbl)

        self.preview_input = QLineEdit(self.header_frame)
        self.preview_input.setPlaceholderText(tr("Type here to preview custom text..."))
        self.preview_input.setText(DEFAULT_PREVIEW_TEXT)
        self.preview_input.setClearButtonEnabled(True)
        input_row.addWidget(self.preview_input, 1)

        self.specimen_combo = QComboBox(self.header_frame)
        self.specimen_combo.setPlaceholderText(tr("Sample Texts"))
        self.specimen_combo.setMinimumWidth(120)
        self.specimen_combo.addItem(tr("Kerning"), KERNING.text)
        for specimen in SPECIMENS:
            self.specimen_combo.addItem(specimen.name, specimen.text)
        self.specimen_combo.setCurrentIndex(-1)
        input_row.addWidget(self.specimen_combo)

        self.btn_reset_text = QPushButton(tr("Reset"), self.header_frame)
        input_row.addWidget(self.btn_reset_text)

        hf_layout.addLayout(input_row)
        layout.addWidget(self.header_frame)

        # 3. Variable Font Axes Bar (shown dynamically when fvar axes exist)
        self.variable_axes_frame = QFrame(self)
        self.variable_axes_frame.setObjectName("FontVariableAxesFrame")
        va_outer = QVBoxLayout(self.variable_axes_frame)
        va_outer.setContentsMargins(*insets("xl", "sm"))
        va_outer.setSpacing(space("xs"))

        va_header = QHBoxLayout()
        self.axes_title_lbl = QLabel(tr("Variable Axes"), self.variable_axes_frame)
        va_header.addWidget(self.axes_title_lbl)
        va_header.addStretch(1)
        self.btn_reset_axes = QPushButton(tr("Reset Axes"), self.variable_axes_frame)
        va_header.addWidget(self.btn_reset_axes)
        va_outer.addLayout(va_header)

        self.variable_axes_layout = QVBoxLayout()
        self.variable_axes_layout.setSpacing(space("xs"))
        va_outer.addLayout(self.variable_axes_layout)
        self.variable_axes_frame.hide()
        layout.addWidget(self.variable_axes_frame)

        # 4. Tabs: Waterfall | Glyphs | Metadata
        self.view_tabs = QTabWidget(self)

        # 4a. Waterfall Tab
        self.scroll_area = QScrollArea(self.view_tabs)
        self.scroll_area.setWidgetResizable(True)

        self.scroll_content = QWidget(self.scroll_area)
        self.waterfall_layout = QVBoxLayout(self.scroll_content)
        self.waterfall_layout.setContentsMargins(*insets("xxl", "window"))
        self.waterfall_layout.setSpacing(space("xl"))

        self._build_waterfall_widgets()
        self.scroll_area.setWidget(self.scroll_content)
        self.view_tabs.addTab(self.scroll_area, tr("Waterfall"))

        # 4b. Real Unicode Glyphs Tab
        self.glyph_tab = QWidget(self.view_tabs)
        gt_layout = QVBoxLayout(self.glyph_tab)
        gt_layout.setContentsMargins(*insets("lg", "md"))
        gt_layout.setSpacing(space("sm"))

        glyph_bar = QHBoxLayout()
        glyph_bar.setSpacing(space("sm"))

        self.glyph_filter_input = QLineEdit(self.glyph_tab)
        self.glyph_filter_input.setPlaceholderText(tr("Filter glyphs by character, U+XXXX, or Unicode name..."))
        self.glyph_filter_input.setClearButtonEnabled(True)
        glyph_bar.addWidget(self.glyph_filter_input, 1)

        self.block_combo = QComboBox(self.glyph_tab)
        self.block_combo.setPlaceholderText(tr("Unicode Block"))
        self.block_combo.setMinimumWidth(150)
        self.block_combo.setMaximumWidth(260)
        glyph_bar.addWidget(self.block_combo)

        self.glyph_count_label = QLabel("", self.glyph_tab)
        glyph_bar.addWidget(self.glyph_count_label)

        self.btn_glyph_prev = QPushButton(tr("Prev"), self.glyph_tab)
        glyph_bar.addWidget(self.btn_glyph_prev)
        self.glyph_page_label = QLabel("1 / 1", self.glyph_tab)
        glyph_bar.addWidget(self.glyph_page_label)
        self.btn_glyph_next = QPushButton(tr("Next"), self.glyph_tab)
        glyph_bar.addWidget(self.btn_glyph_next)
        gt_layout.addLayout(glyph_bar)

        self.glyph_list = QListWidget(self.glyph_tab)
        self.glyph_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.glyph_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.glyph_list.setMovement(QListWidget.Movement.Static)
        self.glyph_list.setUniformItemSizes(True)
        self.glyph_list.setGridSize(QSize(72, 72))
        self.glyph_list.setWrapping(True)
        self.glyph_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        gt_layout.addWidget(self.glyph_list, 1)

        # Glyph metrics & click-to-copy inspector bar
        self.glyph_inspector_frame = QFrame(self.glyph_tab)
        self.glyph_inspector_frame.setObjectName("FontGlyphInspector")
        gi_layout = QHBoxLayout(self.glyph_inspector_frame)
        gi_layout.setContentsMargins(*insets("md", "sm"))
        gi_layout.setSpacing(space("md"))

        self.glyph_preview_label = QLabel("", self.glyph_inspector_frame)
        self.glyph_preview_label.setFixedSize(56, 56)
        self.glyph_preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        gi_layout.addWidget(self.glyph_preview_label)

        self.glyph_meta_label = QLabel(tr("Click a glyph to inspect metrics and copy"), self.glyph_inspector_frame)
        self.glyph_meta_label.setWordWrap(True)
        self.glyph_meta_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        gi_layout.addWidget(self.glyph_meta_label, 1)

        self.glyph_copy_status = QLabel("", self.glyph_inspector_frame)
        gi_layout.addWidget(self.glyph_copy_status)

        self.btn_copy_char = QPushButton(tr("Copy Char"), self.glyph_inspector_frame)
        self.btn_copy_char.setEnabled(False)
        gi_layout.addWidget(self.btn_copy_char)

        self.btn_copy_codepoint = QPushButton(tr("Copy Codepoint"), self.glyph_inspector_frame)
        self.btn_copy_codepoint.setEnabled(False)
        gi_layout.addWidget(self.btn_copy_codepoint)

        gt_layout.addWidget(self.glyph_inspector_frame)
        self.view_tabs.addTab(self.glyph_tab, tr("Glyphs"))

        # 4c. OpenType Metadata Tab
        self.metadata_table = QTableWidget(0, 2, self.view_tabs)
        self.metadata_table.setAlternatingRowColors(True)
        self.metadata_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.metadata_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.metadata_table.verticalHeader().setVisible(False)
        self.metadata_table.horizontalHeader().setStretchLastSection(True)
        self.metadata_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.metadata_table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])
        self.view_tabs.addTab(self.metadata_table, tr("Metadata"))

        # 4d. Comparison with another font
        self.compare_tab = QWidget(self.view_tabs)
        self._compare_layout = QVBoxLayout(self.compare_tab)
        self._compare_layout.setContentsMargins(0, 0, 0, 0)
        self.view_tabs.addTab(self.compare_tab, tr("Compare"))

        layout.addWidget(self.view_tabs, 1)

    def _build_waterfall_widgets(self) -> None:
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
        self.specimen_combo.activated.connect(self._on_specimen_chosen)
        self.block_combo.activated.connect(self._go_to_block)
        self.view_tabs.currentChanged.connect(lambda _index: self._update_comparison())
        self.btn_copy_install.clicked.connect(
            lambda: QApplication.clipboard().setText(WOFF2_INSTALL_COMMAND))
        self.family_combo.currentTextChanged.connect(self._on_family_changed)
        self.style_combo.currentTextChanged.connect(self._on_style_changed)
        self.btn_no_fallback.toggled.connect(self.set_no_font_merging)
        self.btn_reset_axes.clicked.connect(self.reset_variable_axes)

        for tag, btn in self.feature_buttons.items():
            btn.toggled.connect(lambda checked, t=tag: self.set_opentype_feature(t, checked))

        self.glyph_filter_input.textChanged.connect(self._on_glyph_filter_changed)
        self.btn_glyph_prev.clicked.connect(lambda: self._go_glyph_page(self._glyph_page - 1))
        self.btn_glyph_next.clicked.connect(lambda: self._go_glyph_page(self._glyph_page + 1))
        self.glyph_list.itemClicked.connect(self._on_glyph_item_clicked)
        self.btn_copy_char.clicked.connect(self._copy_selected_char)
        self.btn_copy_codepoint.clicked.connect(self._copy_selected_codepoint)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.btn_copy_install.setVisible(
            self._error_state is not None and self._error_state[0] == "woff2_unavailable")
        self.error_banner.show()

    def _update_preview_text(self, text: str) -> None:
        display_text = text if text else DEFAULT_PREVIEW_TEXT
        for _, lbl in self._waterfall_labels:
            lbl.setText(display_text)
        if self._compare is not None:
            self._compare.set_text(display_text)
        if text != self.specimen_combo.currentData():
            self.specimen_combo.setCurrentIndex(-1)

    def _on_specimen_chosen(self, index: int) -> None:
        text = self.specimen_combo.itemData(index)
        if text:
            self.preview_input.setText(text)

    def _mark_supported_specimens(self) -> None:
        """Offer only the languages that the font has letters for."""
        available = set(self._all_codepoints)
        model = self.specimen_combo.model()
        for index, specimen in enumerate((KERNING, *SPECIMENS)):
            item = model.item(index) if isinstance(model, QStandardItemModel) else None
            if item is not None:
                item.setEnabled(not available or specimen.supported_by(available))

    def _build_configured_font(self, point_size: int) -> QFont:
        """Construct a ``QFont`` with current family, style, variable axes, features, and fallback strategy."""
        if not self._font_family:
            f = QFont(self.font())
            f.setPointSize(point_size)
            return f

        if self._font_style:
            font = QFontDatabase.font(self._font_family, self._font_style, point_size)
            if not font.family():
                font = QFont(self._font_family, point_size)
        else:
            font = QFont(self._font_family, point_size)

        self._apply_typography(font)
        for tag, val in self._axis_values.items():
            try:
                font.setVariableAxis(QFont.Tag(tag), float(val))
            except Exception as exc:  # unsupported variable font axis on this Qt/font backend
                _log.debug("Failed to apply variable axis %s=%s: %s", tag, val, exc)

        return font

    def _apply_typography(self, font: QFont) -> None:
        """Options that do not depend on the font: fallback strategy and OpenType features."""
        if self._no_font_merging:
            font.setStyleStrategy(QFont.StyleStrategy.NoFontMerging)
        else:
            font.setStyleStrategy(QFont.StyleStrategy.PreferDefault)

        for tag, enabled in self._feature_states.items():
            try:
                font.setFeature(QFont.Tag(tag), 1 if enabled else 0)
            except Exception as exc:  # unsupported OpenType feature tag on this Qt/font backend
                _log.debug("Failed to apply OpenType feature %s: %s", tag, exc)

    def _apply_active_font(self) -> None:
        """Apply the configured font across alphabet overview, waterfall, and glyph grid."""
        if not self._font_family:
            return
        overview_font = self._build_configured_font(16)
        self.alpha_upper.setFont(overview_font)
        self.alpha_lower.setFont(overview_font)
        self.alpha_num.setFont(overview_font)

        for base_size, lbl in self._waterfall_labels:
            target_size = max(8, min(96, base_size + self._zoom_delta))
            lbl.setFont(self._build_configured_font(target_size))
        self._sync_waterfall_tags()

        self._update_comparison()
        glyph_font = self._build_configured_font(22)
        self.glyph_list.setFont(glyph_font)
        if self._selected_codepoint is not None:
            self._update_glyph_inspector(self._selected_codepoint)

    def _update_comparison(self) -> None:
        """Bring the comparison up to date; it is built when its tab opens for the first time."""
        if self.view_tabs.currentWidget() is not self.compare_tab:
            return
        if self._compare is None:
            self._compare = FontCompareView(
                self.compare_tab, prepare=self._apply_typography, max_bytes=self.MAX_FONT_BYTES)
            self._compare.set_text(self.preview_input.text() or DEFAULT_PREVIEW_TEXT)
            self._compare_layout.addWidget(self._compare)
        if self._font_family:
            title = f"{self._font_family} {self._font_style}".strip()
            self._compare.set_first(title, self._build_configured_font)

    def set_no_font_merging(self, enabled: bool) -> None:
        """Enable or disable ``QFont.StyleStrategy.NoFontMerging``."""
        self._no_font_merging = bool(enabled)
        self.btn_no_fallback.blockSignals(True)
        self.btn_no_fallback.setChecked(self._no_font_merging)
        self.btn_no_fallback.blockSignals(False)
        self._apply_active_font()

    def set_opentype_feature(self, tag: str, enabled: bool) -> None:
        """Toggle an OpenType feature tag (e.g. ``liga``, ``smcp``, ``tnum``)."""
        self._feature_states[tag] = bool(enabled)
        btn = self.feature_buttons.get(tag)
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(bool(enabled))
            btn.blockSignals(False)
        self._apply_active_font()

    def set_variable_axis(self, tag: str, value: float) -> None:
        """Set a variable font axis value (e.g. ``wght=700``) and refresh previews."""
        self._axis_values[tag] = float(value)
        ctrl = self._axis_controls.get(tag)
        if ctrl is not None:
            slider, val_lbl, _info = ctrl
            slider.blockSignals(True)
            slider.setValue(int(round(value * _AXIS_SLIDER_SCALE)))
            slider.blockSignals(False)
            val_lbl.setText(f"{value:.1f}")
        self._apply_active_font()

    def reset_variable_axes(self) -> None:
        """Reset every variable font axis back to its default value."""
        for tag, (slider, val_lbl, info) in self._axis_controls.items():
            self._axis_values[tag] = info.default_value
            slider.blockSignals(True)
            slider.setValue(int(round(info.default_value * _AXIS_SLIDER_SCALE)))
            slider.blockSignals(False)
            val_lbl.setText(f"{info.default_value:.1f}")
        self._apply_active_font()

    def _clear_variable_axis_controls(self) -> None:
        while self.variable_axes_layout.count():
            item = self.variable_axes_layout.takeAt(0)
            if item is not None:
                wid = item.widget()
                if wid is not None:
                    wid.setParent(None)
                    wid.deleteLater()
        self._axis_controls.clear()
        self._axis_values.clear()
        self.variable_axes_frame.hide()

    def _build_variable_axis_controls(self, axes: list[VariableAxisInfo]) -> None:
        self._clear_variable_axis_controls()
        if not axes:
            return
        for info in axes:
            row = QWidget(self.variable_axes_frame)
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(0, 0, 0, 0)
            r_layout.setSpacing(space("sm"))

            name_lbl = QLabel(f"{info.name} ({info.tag})", row)
            name_lbl.setMinimumWidth(140)
            r_layout.addWidget(name_lbl)

            slider = QSlider(Qt.Orientation.Horizontal, row)
            slider.setMinimum(int(round(info.min_value * _AXIS_SLIDER_SCALE)))
            slider.setMaximum(int(round(info.max_value * _AXIS_SLIDER_SCALE)))
            slider.setValue(int(round(info.default_value * _AXIS_SLIDER_SCALE)))
            r_layout.addWidget(slider, 1)

            val_lbl = QLabel(f"{info.default_value:.1f}", row)
            val_lbl.setMinimumWidth(52)
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            r_layout.addWidget(val_lbl)

            self._axis_values[info.tag] = info.default_value
            self._axis_controls[info.tag] = (slider, val_lbl, info)
            slider.valueChanged.connect(
                lambda raw_v, t=info.tag: self.set_variable_axis(t, raw_v / float(_AXIS_SLIDER_SCALE))
            )
            self.variable_axes_layout.addWidget(row)

        self.variable_axes_frame.show()

    def _populate_styles_for_family(self, family: str) -> list[str]:
        styles = list(QFontDatabase.styles(family))
        self.style_combo.blockSignals(True)
        self.style_combo.clear()
        if styles:
            self.style_combo.addItems(styles)
            self.style_combo.setEnabled(True)
            self._font_style = styles[0]
        else:
            self.style_combo.setEnabled(False)
            self._font_style = ""
        self.style_combo.blockSignals(False)
        return styles

    def _on_family_changed(self, family: str) -> None:
        if not family or family == self._font_family:
            return
        self._font_family = family
        self.font_title_label.setText(family)
        styles = self._populate_styles_for_family(family)
        if self._font_info is not None:
            ext, file_size, name, _old_styles = self._font_info
            self._font_info = (ext, file_size, name, styles)
            self._render_font_info()
        # Re-parse TTC face metadata if this is a multi-face collection.
        if self._sfnt_bytes and self._metadata is not None and self._metadata.num_faces > 1:
            face_idx = max(0, self.family_combo.currentIndex())
            sfnt = self._sfnt_bytes
            self._job.start(
                lambda _ctx: parse_sfnt_metadata(sfnt, face_index=face_idx),
                on_done=self._show_face_metadata,
            )
        self._apply_active_font()

    def _on_style_changed(self, style: str) -> None:
        if not style or style == self._font_style:
            return
        self._font_style = style
        self._apply_active_font()

    def _discover_codepoints(self) -> list[int]:
        if self._metadata is not None and self._metadata.codepoints:
            return list(self._metadata.codepoints)
        # Fallback to QRawFont probing for synthetic or non-SFNT fonts.
        if not self._font_family:
            return []
        raw_font = QRawFont.fromFont(self._build_configured_font(20))
        if not raw_font.isValid():
            return []
        found: list[int] = []
        for cp in range(0x0020, 0x0250):
            if raw_font.supportsCharacter(cp):
                found.append(cp)
        return found

    def _populate_glyphs_from_metadata(self) -> None:
        self._all_codepoints = self._discover_codepoints()
        self._mark_supported_specimens()
        self.block_combo.clear()
        for name, first, count in blocks_of(self._all_codepoints):
            self.block_combo.addItem(f"{name} ({count})", first)
        self.block_combo.setCurrentIndex(-1)
        self._filtered_codepoints = filter_codepoints(
            self._all_codepoints, self.glyph_filter_input.text()
        )
        self._glyph_page = 0
        self._selected_codepoint = None
        self.btn_copy_char.setEnabled(False)
        self.btn_copy_codepoint.setEnabled(False)
        self.glyph_preview_label.setText("")
        self.glyph_copy_status.setText("")
        self.glyph_meta_label.setText(tr("Click a glyph to inspect metrics and copy"))
        self._render_glyph_page()

    def _on_glyph_filter_changed(self, text: str) -> None:
        self._filtered_codepoints = filter_codepoints(self._all_codepoints, text)
        self._glyph_page = 0
        self._render_glyph_page()

    def _go_to_block(self, index: int) -> None:
        """Show the first glyph of the chosen Unicode block at the top of the grid."""
        first = self.block_combo.itemData(index)
        if first is None:
            return
        self.glyph_filter_input.clear()
        self._go_glyph_page(first // GLYPHS_PER_PAGE)
        item = self.glyph_list.item(first % GLYPHS_PER_PAGE)
        if item is not None:
            self.glyph_list.setCurrentItem(item)
            self.glyph_list.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtTop)
            self._selected_codepoint = item.data(Qt.ItemDataRole.UserRole)
            self._update_glyph_inspector(self._selected_codepoint)

    def _go_glyph_page(self, page: int) -> None:
        total_pages = max(1, (len(self._filtered_codepoints) + GLYPHS_PER_PAGE - 1) // GLYPHS_PER_PAGE)
        clamped = max(0, min(page, total_pages - 1))
        if clamped != self._glyph_page:
            self._glyph_page = clamped
            self._render_glyph_page()

    def _render_glyph_page(self) -> None:
        self.glyph_list.clear()
        total = len(self._filtered_codepoints)
        total_pages = max(1, (total + GLYPHS_PER_PAGE - 1) // GLYPHS_PER_PAGE)
        self._glyph_page = max(0, min(self._glyph_page, total_pages - 1))

        start = self._glyph_page * GLYPHS_PER_PAGE
        end = min(total, start + GLYPHS_PER_PAGE)
        page_cps = self._filtered_codepoints[start:end]

        glyph_font = self._build_configured_font(22)
        self.glyph_list.setFont(glyph_font)

        for cp in page_cps:
            ch = chr(cp)
            cp_str = format_codepoint(cp)
            item = QListWidgetItem(ch)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setSizeHint(QSize(64, 64))
            item.setData(Qt.ItemDataRole.UserRole, cp)
            name = describe_codepoint(cp)
            item.setToolTip(f"{cp_str}  {name}" if name else cp_str)
            self.glyph_list.addItem(item)

        self.glyph_count_label.setText(safe_tr("%d glyphs", total))
        self.glyph_page_label.setText(f"{self._glyph_page + 1} / {total_pages}")
        self.btn_glyph_prev.setEnabled(self._glyph_page > 0)
        self.btn_glyph_next.setEnabled(self._glyph_page + 1 < total_pages)

    def _update_glyph_inspector(self, cp: int) -> None:
        ch = chr(cp)
        cp_str = format_codepoint(cp)
        uni_name = describe_codepoint(cp) or tr("Unnamed")

        preview_font = self._build_configured_font(32)
        self.glyph_preview_label.setFont(preview_font)
        self.glyph_preview_label.setText(ch)

        fm = QFontMetricsF(preview_font)
        advance = fm.horizontalAdvance(ch)
        bbox = fm.tightBoundingRect(ch)
        ascent = fm.ascent()
        descent = fm.descent()

        self.glyph_meta_label.setText(
            f"<b>{cp_str}</b> — {uni_name}<br/>"
            + safe_tr(
                "Advance: %.1f px • Bounds: %.1f×%.1f px • Ascent: %.1f • Descent: %.1f",
                advance,
                bbox.width(),
                bbox.height(),
                ascent,
                descent,
            )
        )
        self.btn_copy_char.setEnabled(True)
        self.btn_copy_codepoint.setEnabled(True)

    def _on_glyph_item_clicked(self, item: QListWidgetItem) -> None:
        cp = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(cp, int):
            self._selected_codepoint = cp
            self._update_glyph_inspector(cp)
            self.copy_glyph(cp, mode="char")

    def copy_glyph(self, cp: int, *, mode: str = "char") -> str:
        """Copy the glyph character or ``U+XXXX`` codepoint to the clipboard."""
        text = format_codepoint(cp) if mode == "codepoint" else chr(cp)
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self.glyph_copy_status.setText(safe_tr("Copied: %s", text))
        self.glyph_copied.emit(cp, text)
        return text

    def _copy_selected_char(self) -> None:
        if self._selected_codepoint is not None:
            self.copy_glyph(self._selected_codepoint, mode="char")

    def _copy_selected_codepoint(self) -> None:
        if self._selected_codepoint is not None:
            self.copy_glyph(self._selected_codepoint, mode="codepoint")

    def _populate_metadata_table(self) -> None:
        self.metadata_table.setRowCount(0)
        meta = self._metadata
        rows: list[tuple[str, str]] = []

        if self._font_info is not None:
            ext, file_size, filename, styles = self._font_info
            rows.append((tr("File Name"), filename))
            rows.append((tr("Container Format"), ext))
            rows.append((tr("File Size"), _format_size(file_size)))
            if len(self._font_families) > 1:
                rows.append((tr("Families"), ", ".join(self._font_families)))
            if styles:
                rows.append((tr("Styles"), ", ".join(styles)))

        if meta is not None:
            if meta.sfnt_format:
                rows.append((tr("SFNT Format"), meta.sfnt_format))
            if meta.num_faces > 1:
                rows.append((tr("Collection Faces"), str(meta.num_faces)))
            if meta.family:
                rows.append((tr("Family"), meta.family))
            if meta.subfamily:
                rows.append((tr("Subfamily"), meta.subfamily))
            if meta.full_name:
                rows.append((tr("Full Name"), meta.full_name))
            if meta.postscript_name:
                rows.append((tr("PostScript Name"), meta.postscript_name))
            if meta.version:
                rows.append((tr("Version"), meta.version))
            if meta.font_revision:
                rows.append((tr("Font Revision"), meta.font_revision))
            if meta.num_glyphs:
                rows.append((tr("Glyph Count"), str(meta.num_glyphs)))
            if meta.codepoints:
                rows.append((tr("Unicode Codepoints"), str(len(meta.codepoints))))
            if meta.units_per_em:
                rows.append((tr("Units per EM"), str(meta.units_per_em)))
                rows.append((tr("Ascent / Descent / Line Gap"), f"{meta.ascent} / {meta.descent} / {meta.line_gap}"))
                x0, y0, x1, y1 = meta.bbox
                rows.append((tr("Bounding Box"), f"({x0}, {y0}) – ({x1}, {y1})"))
            if meta.axes:
                axes_str = ", ".join(
                    f"{a.name} ({a.tag}: {a.min_value:g}–{a.max_value:g}, default {a.default_value:g})"
                    for a in meta.axes
                )
                rows.append((tr("Variable Axes"), axes_str))
            if meta.designer:
                rows.append((tr("Designer"), meta.designer))
            if meta.manufacturer:
                rows.append((tr("Manufacturer"), meta.manufacturer))
            if meta.copyright:
                rows.append((tr("Copyright"), meta.copyright))
            if meta.license:
                rows.append((tr("License"), meta.license))
            if meta.tables:
                rows.append((tr("OpenType Tables"), ", ".join(meta.tables)))

        self.metadata_table.setRowCount(len(rows))
        for r_idx, (prop, val) in enumerate(rows):
            self.metadata_table.setItem(r_idx, 0, QTableWidgetItem(prop))
            self.metadata_table.setItem(r_idx, 1, QTableWidgetItem(val))

    def load(self, filepath: str) -> None:
        self.cleanup()
        self.bind_theme(self._on_theme_changed)
        self.filepath = filepath
        self._is_loaded = True
        self._error_state = None
        self.error_banner.hide()

        try:
            st = os.stat(filepath)
        except OSError:
            self._error_state = ("empty", "")
            self._show_error(tr("Font file is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._error_state = ("special", filepath)
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._error_state = ("empty", "")
            self._show_error(tr("Font file is empty or missing."))
            return

        file_size = st.st_size
        ext_upper = os.path.splitext(filepath)[1].upper().replace(".", "")
        max_bytes = self.MAX_FONT_BYTES

        def work(context: JobContext) -> Optional[FontMetadata]:
            data = read_font(context, filepath, max_bytes)
            context.publish(data)
            return parse_sfnt_metadata(data.sfnt) if data.sfnt else None

        self.font_info_label.setText(tr("Loading…"))
        self._job.start(
            work,
            on_partial=lambda data: self._show_specimen(data, ext_upper, file_size),
            on_done=self._show_metadata,
            on_error=self._on_load_failed,
        )

    def _on_load_failed(self, error: Exception) -> None:
        if isinstance(error, FontLoadError):
            self._error_state = (error.kind, error.detail)
        else:
            self._error_state = ("load_failed", str(error))
        _log.debug("Could not load font %s: %s", self.filepath, error)
        self.font_info_label.setText("")
        self._show_error(load_error_message(*self._error_state))

    def _show_specimen(self, data: FontData, ext_upper: str, file_size: int) -> None:
        """First paint: register the font with Qt and draw the waterfall."""
        try:
            self._font_id, families = register_font(data, self.filepath)
        except FontLoadError as error:
            self._job.cancel()
            self._on_load_failed(error)
            return
        self._sfnt_bytes = data.sfnt
        self._font_families = families
        self._font_family = families[0]

        self.family_combo.blockSignals(True)
        self.family_combo.clear()
        self.family_combo.addItems(families)
        self.family_combo.setEnabled(len(families) > 0)
        self.family_combo.blockSignals(False)

        styles = self._populate_styles_for_family(self._font_family)
        self.font_title_label.setText(self._font_family)
        self._font_info = (ext_upper, file_size, os.path.basename(self.filepath), styles)
        self._render_font_info()
        self._apply_active_font()

    def _show_metadata(self, metadata: Optional[FontMetadata]) -> None:
        """Second step: variable axes, the metadata table and the glyph grid."""
        if metadata is None:
            metadata = self._metadata_from_system()
        self._metadata = metadata
        self._build_variable_axis_controls(metadata.axes if metadata else [])
        self._populate_metadata_table()
        self._populate_glyphs_from_metadata()
        if metadata is not None and metadata.axes:
            self._apply_active_font()

    def _metadata_from_system(self) -> Optional[FontMetadata]:
        """Metadata of a web font that only the system could unpack."""
        raw_font = QRawFont.fromFont(self._build_configured_font(20))
        tables = {tag: bytes(raw_font.fontTable(tag).data()) for tag in _METADATA_TABLES}
        present = {tag: data for tag, data in tables.items() if data}
        return parse_sfnt_metadata(build_sfnt(present)) if present else None

    def _show_face_metadata(self, metadata: FontMetadata) -> None:
        self._metadata = metadata
        self._populate_metadata_table()
        self._populate_glyphs_from_metadata()

    def _sync_waterfall_tags(self) -> None:
        """Keep the 'N pt' captions equal to the size each sample is drawn at."""
        for tag, (_size, lbl) in zip(self._waterfall_tags, self._waterfall_labels, strict=False):
            tag.setText(f"{lbl.font().pointSize()} pt")

    def show_search_bar(self) -> None:
        self.preview_input.setFocus()
        self.preview_input.selectAll()

    def zoom_in(self) -> None:
        self._zoom_delta = min(48, self._zoom_delta + 2)
        for _size, lbl in self._waterfall_labels:
            font = lbl.font()
            font.setPointSize(min(96, font.pointSize() + 2))
            lbl.setFont(font)
        self._sync_waterfall_tags()

    def zoom_out(self) -> None:
        self._zoom_delta = max(-24, self._zoom_delta - 2)
        for _size, lbl in self._waterfall_labels:
            font = lbl.font()
            font.setPointSize(max(8, font.pointSize() - 2))
            lbl.setFont(font)
        self._sync_waterfall_tags()

    def reset_zoom(self) -> None:
        self._zoom_delta = 0
        if self._font_family:
            self._apply_active_font()
        else:
            for size, lbl in self._waterfall_labels:
                font = QFont(lbl.font())
                font.setPointSize(size)
                lbl.setFont(font)
            self._sync_waterfall_tags()

    def cleanup(self) -> None:
        super().cleanup()
        self._job.cancel()
        if self._font_id >= 0:
            try:
                QFontDatabase.removeApplicationFont(self._font_id)
            except Exception as exc:  # Font already unregistered.
                _log.debug("Failed to remove application font %s: %s", self._font_id, exc)
            self._font_id = -1
            self._font_family = ""

        if self._compare is not None:
            self._compare.cleanup()
        self._font_families.clear()
        self._font_style = ""
        self.block_combo.clear()
        self._sfnt_bytes = b""
        self._metadata = None
        self._zoom_delta = 0
        self._all_codepoints.clear()
        self._filtered_codepoints.clear()
        self._selected_codepoint = None
        self._error_state = None
        self._clear_variable_axis_controls()

        self.family_combo.blockSignals(True)
        self.family_combo.clear()
        self.family_combo.setEnabled(False)
        self.family_combo.blockSignals(False)

        self.style_combo.blockSignals(True)
        self.style_combo.clear()
        self.style_combo.setEnabled(False)
        self.style_combo.blockSignals(False)

        default_font = self.font()
        for lbl in (self.alpha_upper, self.alpha_lower, self.alpha_num):
            lbl.setFont(default_font)
        for size, lbl in self._waterfall_labels:
            sized = QFont(default_font)
            sized.setPointSize(size)
            lbl.setFont(sized)
        self._sync_waterfall_tags()

        self.glyph_list.clear()
        self.glyph_count_label.setText("")
        self.glyph_page_label.setText("1 / 1")
        self.glyph_preview_label.setText("")
        self.glyph_copy_status.setText("")
        self.glyph_meta_label.setText(tr("Click a glyph to inspect metrics and copy"))
        self.btn_copy_char.setEnabled(False)
        self.btn_copy_codepoint.setEnabled(False)
        self.metadata_table.setRowCount(0)

        self.font_title_label.setText(tr("No Font Loaded"))
        self._font_info = None
        self.font_info_label.setText("")

    def _render_font_info(self) -> None:
        """Render the 'EXT • size • name • Styles: …' line for the loaded font."""
        if self._font_info is None:
            return
        ext, file_size, name, styles = self._font_info
        styles_str = f" • {safe_tr('Styles: %s', ', '.join(styles[:4]))}" if styles else ""
        self.font_info_label.setText(f"{ext} • {_format_size(file_size)} • {name}{styles_str}")

    def summary_lines(self) -> list[str]:
        table = self.metadata_table
        rows = ((table.item(row, 0), table.item(row, 1)) for row in range(table.rowCount()))
        return [f"{label.text()}: {value.text()}" for label, value in rows if label and value]

    def retranslate_ui(self) -> None:
        self.family_lbl.setText(tr("Family:"))
        self.style_lbl.setText(tr("Style:"))
        self.btn_no_fallback.setText(tr("No Fallback"))
        self.btn_no_fallback.setToolTip(
            tr("Disable OS font fallback (NoFontMerging) to reveal missing glyphs")
        )
        self.features_lbl.setText(tr("OpenType:"))
        for tag, btn in self.feature_buttons.items():
            btn.setToolTip(_feature_tooltip(tag))

        self.btn_reset_text.setText(tr("Reset"))
        self.preview_input.setPlaceholderText(tr("Type here to preview custom text..."))
        self.input_lbl.setText(tr("Preview Text:"))
        self.axes_title_lbl.setText(tr("Variable Axes"))
        self.btn_reset_axes.setText(tr("Reset Axes"))
        self.ac_title.setText(tr("GLYPH OVERVIEW"))

        self.view_tabs.setTabText(0, tr("Waterfall"))
        self.view_tabs.setTabText(1, tr("Glyphs"))
        self.view_tabs.setTabText(2, tr("Metadata"))
        self.view_tabs.setTabText(3, tr("Compare"))
        if self._compare is not None:
            self._compare.retranslate_ui()
        self.specimen_combo.setPlaceholderText(tr("Sample Texts"))
        self.specimen_combo.setItemText(0, tr("Kerning"))
        self.block_combo.setPlaceholderText(tr("Unicode Block"))
        self.btn_copy_install.setText(tr("Copy"))

        self.glyph_filter_input.setPlaceholderText(
            tr("Filter glyphs by character, U+XXXX, or Unicode name...")
        )
        self.btn_glyph_prev.setText(tr("Prev"))
        self.btn_glyph_next.setText(tr("Next"))
        self.btn_copy_char.setText(tr("Copy Char"))
        self.btn_copy_codepoint.setText(tr("Copy Codepoint"))
        self.metadata_table.setHorizontalHeaderLabels([tr("Property"), tr("Value")])

        if self._selected_codepoint is not None:
            self._update_glyph_inspector(self._selected_codepoint)
        else:
            self.glyph_meta_label.setText(tr("Click a glyph to inspect metrics and copy"))

        if self._all_codepoints:
            self.glyph_count_label.setText(safe_tr("%d glyphs", len(self._filtered_codepoints)))
        if self._metadata is not None or self._font_info is not None:
            self._populate_metadata_table()

        if self._font_id < 0:
            self.font_title_label.setText(tr("No Font Loaded"))
        self._render_font_info()
        if self._error_state is not None:
            self._show_error(load_error_message(*self._error_state))
