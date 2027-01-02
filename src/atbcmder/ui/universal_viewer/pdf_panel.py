"""Viewer panel for PDF files using native PySide6.QtPdf with rich navigation and reading modes."""
from __future__ import annotations

import hashlib
import logging
import os
import stat
import sys
import time
from typing import Iterator, Optional

from PySide6.QtWidgets import (
    QApplication, QFileDialog, QMenu, QScrollArea,
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QWidget, QSplitter, QTreeView, QSpinBox, QLineEdit, QComboBox,
    QSlider, QStackedWidget, QListWidget, QListWidgetItem, QGraphicsColorizeEffect,
    QButtonGroup, QFrame
)
from PySide6.QtCore import Qt, QPointF, QEvent, QCoreApplication, QObject, QModelIndex, QRectF, QSize, QTimer
from PySide6.QtGui import (
    QAction, QWheelEvent, QKeyEvent, QResizeEvent, QColor, QKeySequence,
    QDesktopServices, QPixmap,
)

from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .pdf_helpers import (
    DprInvertColorEffect,
    MAX_PDF_STATE_ENTRIES,
    PdfSelectionOverlay,
    compute_dual_spread,
    find_link_at,
    print_pdf_document,
    prune_pdf_state_entries,
    render_pdf_page_image,
    stamp_pdf_state,
    tidy_context,
)
from .office_support import DocumentPlaceholder
from .pdf_details_view import PdfDetailsView
from .pdf_password_dialog import PdfPasswordDialog
from .pdf_properties_dialog import PdfPropertiesDialog
from .pdf_thumbnail_list import PdfThumbnailList
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.config import Config
from atbcmder.ui.utils import _is_dark_mode
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill
from ..main_window_support import _safe_delete_later

_log = logging.getLogger(__name__)
_SESSION_PASSWORDS: dict[str, str] = {}

try:
    from PySide6.QtPdf import QPdfDocument, QPdfBookmarkModel, QPdfSearchModel, QPdfLink, QPdfLinkModel
    from PySide6.QtPdfWidgets import QPdfView
    from .pdf_layout import forget_layout, page_at, rects_on_screen
    from .pdf_prerender import PdfPageCover, PdfPagePrerenderer
    from .pdf_selection import PdfTextPicker, TextSelection
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False

try:
    from PySide6.QtPrintSupport import QPrinter, QPrintDialog
    QTPRINT_AVAILABLE = True
except ImportError:
    QTPRINT_AVAILABLE = False

# Backwards-compatible alias for the DPR-aware night mode effect.
InvertColorEffect = DprInvertColorEffect


class PdfPanel(BaseViewerPanel):
    """Comprehensive viewer panel for PDF files with bookmarks, thumbnails, search, and reading themes."""

    SUPPORTED_EXTENSIONS = frozenset({".pdf"})
    REQUIRED_PACKAGES = []

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM

    #: Larger files show a loading state for one event-loop turn before Qt parses them.
    DEFER_OPEN_BYTES: int = 1024 * 1024
    MAX_LISTED_RESULTS: int = 300
    #: Characters before a match in the list of results, few enough to keep the match in sight.
    RESULT_CONTEXT: int = 24

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)

        self.filepath: str = ""
        self.doc: Optional[QPdfDocument] = None
        self.view: Optional[QPdfView] = None
        self.view_right: Optional[QPdfView] = None
        self.bookmark_model: Optional[QPdfBookmarkModel] = None
        self.search_model: Optional[QPdfSearchModel] = None
        self.nav = None
        self.nav_right = None

        self._last_page_turn: float = 0
        self._syncing_scroll: bool = False
        self._search_current_index: int = -1
        self._current_theme: str = "normal"
        self._rotation_angle: int = 0
        self._dual_cover_offset: bool = False
        self._right_to_left: bool = False

        # Text selection & link tracking state
        self.link_model: Optional[QPdfLinkModel] = None
        self._drag_active: bool = False
        self._drag_moved: bool = False
        self._drag_view: Optional[QPdfView] = None
        self._drag_page: int = -1
        self._drag_start_pdf: QPointF = QPointF()
        self._drag_start_vp: QPointF = QPointF()
        self._selected_text: str = ""
        self._selected_bounds: dict[int, list[QRectF]] = {}  # by page, in PDF units
        self._selected_view: Optional[QPdfView] = None

        if not QTPDF_AVAILABLE:
            error_lbl = QLabel(tr("PySide6.QtPdf is not available in this environment."))
            error_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.layout.addWidget(error_lbl)
            return

        self.doc = QPdfDocument(self)
        self._text_picker = PdfTextPicker(self.doc)

        # ── View stack (native QPdfView vs rotated DPR-rendered view) ─
        self.view_stack = QStackedWidget(self)

        # ── Views container ──────────────────────────────────────────
        self.views_container = QWidget(self.view_stack)
        self.views_layout = QHBoxLayout(self.views_container)
        self.views_layout.setContentsMargins(0, 0, 0, 0)
        self.views_layout.setSpacing(space("xxs"))

        self.view = QPdfView(self.views_container)
        self.view.setDocument(self.doc)
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.view.viewport().setMouseTracking(True)

        self.view_right = QPdfView(self.views_container)
        self.view_right.setDocument(self.doc)
        self.view_right.setPageMode(QPdfView.PageMode.MultiPage)
        self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.view_right.viewport().setMouseTracking(True)
        self.view_right.hide()

        # Blank right-hand slot shown on solo cover or unpaired trailing page in Dual View
        self.view_right_blank = QWidget(self.views_container)
        self.view_right_blank.setObjectName("PdfBlankTrailingSlot")
        self.view_right_blank.hide()

        self.views_layout.addWidget(self.view, 1)
        self.views_layout.addWidget(self.view_right, 1)
        self.views_layout.addWidget(self.view_right_blank, 1)

        # Translucent selection overlays on both viewports
        self.selection_overlay_left = PdfSelectionOverlay(self.view.viewport())
        self.selection_overlay_left.setGeometry(self.view.viewport().rect())
        self.selection_overlay_left.hide()
        self.selection_overlay_right = PdfSelectionOverlay(self.view_right.viewport())
        self.selection_overlay_right.setGeometry(self.view_right.viewport().rect())
        self.selection_overlay_right.hide()

        # Neighbouring pages rendered ahead; they cover the view right after a page flip.
        self._page_cache = PdfPagePrerenderer(self)
        self._covers = (PdfPageCover(self.view, self._page_cache), PdfPageCover(self.view_right, self._page_cache))
        self._prerender_timer = QTimer(self)
        self._prerender_timer.setSingleShot(True)
        self._prerender_timer.timeout.connect(self._prerender_neighbors)

        self.view_stack.addWidget(self.views_container)

        # Index 1: Rotated page view (used when _rotation_angle % 360 != 0)
        self.rotated_scroll = QScrollArea(self.view_stack)
        self.rotated_scroll.setWidgetResizable(True)
        self.rotated_scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rotated_container = QWidget(self.rotated_scroll)
        self._rotated_layout = QHBoxLayout(self._rotated_container)
        self._rotated_layout.setContentsMargins(12, 12, 12, 12)
        self._rotated_layout.setSpacing(12)
        self._rotated_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rotated_left_lbl = QLabel(self._rotated_container)
        self.rotated_left_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rotated_right_lbl = QLabel(self._rotated_container)
        self.rotated_right_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rotated_right_lbl.hide()
        self._rotated_layout.addWidget(self.rotated_left_lbl)
        self._rotated_layout.addWidget(self.rotated_right_lbl)
        self.rotated_scroll.setWidget(self._rotated_container)
        self.view_stack.addWidget(self.rotated_scroll)

        # Index 2: shown while a large document is being opened
        self.loading_page = DocumentPlaceholder(self.view_stack)
        self.view_stack.addWidget(self.loading_page)
        self._open_timer = QTimer(self)
        self._open_timer.setSingleShot(True)
        self._open_timer.timeout.connect(self._open_document)
        # Bookmarks and thumbnails are not part of the first paint.
        self._sidebar_timer = QTimer(self)
        self._sidebar_timer.setSingleShot(True)
        self._sidebar_timer.timeout.connect(self._populate_sidebar)

        self.nav = self.view.pageNavigator()
        self.nav_right = self.view_right.pageNavigator()

        # Link Model Setup
        self.link_model = QPdfLinkModel(self)
        self.link_model.setDocument(self.doc)

        # Search Model Setup
        self.search_model = QPdfSearchModel(self)
        self.search_model.setDocument(self.doc)
        self.view.setSearchModel(self.search_model)
        self.view_right.setSearchModel(self.search_model)
        self.search_model.countChanged.connect(self._on_search_count_changed)
        self._results_timer = QTimer(self)
        self._results_timer.setSingleShot(True)
        self._results_timer.setInterval(150)
        self._results_timer.timeout.connect(self._list_search_results)

        # ── Top Toolbar Controls ─────────────────────────────────────
        self._setup_top_toolbar()

        # ── Sidebar Setup ───────────────────────────────────────────
        self._setup_sidebar()

        # ── Main Splitter ───────────────────────────────────────────
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.sidebar_widget)
        self.splitter.addWidget(self.view_stack)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 4)
        self.layout.addWidget(self.splitter, stretch=1)

        # ── Integrated Bottom Search Bar ────────────────────────────
        self._setup_search_bar()

        # ── Navigation & Zoom Signals ───────────────────────────────
        self.nav.currentPageChanged.connect(self._on_page_changed)
        self.nav.backAvailableChanged.connect(self._update_history_buttons)
        self.nav.forwardAvailableChanged.connect(self._update_history_buttons)
        self.view.zoomFactorChanged.connect(self._on_zoom_changed)
        self.view.zoomFactorChanged.connect(self._schedule_prerender)

        self.view.verticalScrollBar().valueChanged.connect(self._sync_scroll)
        self.view_right.verticalScrollBar().valueChanged.connect(self._sync_scroll)
        self.view.verticalScrollBar().valueChanged.connect(self._refresh_selection_overlay)
        self.view.horizontalScrollBar().valueChanged.connect(self._refresh_selection_overlay)
        self.view_right.verticalScrollBar().valueChanged.connect(self._refresh_selection_overlay)
        self.view_right.horizontalScrollBar().valueChanged.connect(self._refresh_selection_overlay)

        # Event Filters
        self.bookmark_view.viewport().installEventFilter(self)
        self.view.viewport().installEventFilter(self)
        self.view_right.viewport().installEventFilter(self)
        self.view.installEventFilter(self)
        self.view_right.installEventFilter(self)
        self.search_input.installEventFilter(self)

        # Panel-scoped shortcuts (also work when embedded in Quick View)
        from PySide6.QtGui import QShortcut
        self._shortcut_find = QShortcut(QKeySequence.StandardKey.Find, self)
        self._shortcut_find.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_find.activated.connect(self.show_search_bar)

        self._shortcut_props = QShortcut(QKeySequence("Ctrl+I"), self)
        self._shortcut_props.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_props.activated.connect(self.show_properties)

        self._shortcut_copy = QShortcut(QKeySequence.StandardKey.Copy, self)
        self._shortcut_copy.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_copy.activated.connect(self.copy_selection)

        self._shortcut_print = QShortcut(QKeySequence.StandardKey.Print, self)
        self._shortcut_print.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_print.activated.connect(self.print_document)

        self._apply_ui_theme()
        self.bind_theme(self._on_ui_theme_changed)

    @property
    def is_loading(self) -> bool:
        return QTPDF_AVAILABLE and (self._open_timer.isActive() or self._sidebar_timer.isActive())

    def _on_ui_theme_changed(self, _theme: str = "") -> None:
        self._apply_ui_theme()

    def _apply_toolbar_icons(self) -> None:
        """Tint the monochrome Lucide toolbar icons for the current appearance."""
        from ..utils import lucide_icon
        for attr, icon_name in (
            ("rotate_ccw_btn", "viewer-rotate-ccw"),
            ("rotate_btn", "viewer-rotate-cw"),
            ("history_back_btn", "edit-undo"),
            ("prev_btn", "chevron-left"),
            ("next_btn", "chevron-right"),
            ("history_forward_btn", "edit-redo"),
        ):
            button = getattr(self, attr, None)
            icon = lucide_icon(icon_name, 16)
            if button is not None and icon is not None:
                button.setIcon(icon)

    def _apply_ui_theme(self) -> None:
        if not QTPDF_AVAILABLE or not hasattr(self, "page_spin"):
            return
        self._apply_toolbar_icons()
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _is_dark_mode()
            if not dark:
                try:
                    from atbcmder.core.theme_manager import ThemeManager
                    dark = ThemeManager.instance().is_dark()
                except Exception:
                    dark = False
            border = "rgba(255, 255, 255, 0.22)" if dark else "rgba(0, 0, 0, 0.15)"
            style = (
                f"QSpinBox {{ border: 1px solid {border}; border-radius: 4px; padding: 1px 2px; }} "
                f"QSpinBox:focus {{ border: 1.5px solid {accent_fill()}; }} "
                "QSpinBox::up-button, QSpinBox::down-button { width: 0px; height: 0px; border: none; }"
            )
            if self.page_spin.styleSheet() != style:
                self.page_spin.setStyleSheet(style)
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_ui_theme()

    def _setup_top_toolbar(self) -> None:
        """Create top toolbar widgets with all controls."""
        self.toolbar_widget = QWidget(self)
        self.toolbar_layout = QHBoxLayout(self.toolbar_widget)
        self.toolbar_layout.setContentsMargins(*insets("sm", "xs"))
        self.toolbar_layout.setSpacing(space("xs"))

        # Sidebar toggle
        self.toggle_bookmarks_btn = QPushButton(tr("Sidebar"))
        self.toggle_bookmarks_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.toggle_bookmarks_btn.setAutoDefault(False)
        self.toggle_bookmarks_btn.setCheckable(True)
        self.toggle_bookmarks_btn.setChecked(False)
        self.toggle_bookmarks_btn.setToolTip(tr("Toggle Sidebar (Bookmarks, Thumbnails, Search)"))
        self.toggle_bookmarks_btn.clicked.connect(self._toggle_sidebar)
        self.toolbar_layout.addWidget(self.toggle_bookmarks_btn)

        # Dual View toggle
        self.toggle_dual_btn = QPushButton(tr("Dual View"))
        self.toggle_dual_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.toggle_dual_btn.setAutoDefault(False)
        self.toggle_dual_btn.setCheckable(True)
        self.toggle_dual_btn.setToolTip(tr("Two-Page Spread View"))
        self.toggle_dual_btn.clicked.connect(self._toggle_dual_mode)
        self.toolbar_layout.addWidget(self.toggle_dual_btn)

        # Cover page offset toggle (Dual View only)
        self.toggle_cover_offset_btn = QPushButton(tr("Cover Offset"))
        self.toggle_cover_offset_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.toggle_cover_offset_btn.setAutoDefault(False)
        self.toggle_cover_offset_btn.setCheckable(True)
        self.toggle_cover_offset_btn.setChecked(False)
        self.toggle_cover_offset_btn.setToolTip(tr("Display Page 1 Solo as Book Cover in Dual View"))
        self.toggle_cover_offset_btn.clicked.connect(self._toggle_cover_offset)
        self.toggle_cover_offset_btn.hide()
        self.toolbar_layout.addWidget(self.toggle_cover_offset_btn)

        # Books that are read from right to left (Dual View only)
        self.toggle_rtl_btn = QPushButton(tr("Right to Left"))
        self.toggle_rtl_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.toggle_rtl_btn.setAutoDefault(False)
        self.toggle_rtl_btn.setCheckable(True)
        self.toggle_rtl_btn.clicked.connect(self.set_right_to_left)
        self.toggle_rtl_btn.hide()
        self.toolbar_layout.addWidget(self.toggle_rtl_btn)

        # Single / Continuous page mode toggle
        self.toggle_page_mode_btn = QPushButton(tr("Single Page"))
        self.toggle_page_mode_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.toggle_page_mode_btn.setAutoDefault(False)
        self.toggle_page_mode_btn.setCheckable(True)
        self.toggle_page_mode_btn.setToolTip(tr("Toggle Single Page / Continuous Scroll"))
        self.toggle_page_mode_btn.clicked.connect(self._toggle_page_mode)
        self.toolbar_layout.addWidget(self.toggle_page_mode_btn)

        compact_btn_style = "padding: 2px 4px;"

        # Rotation buttons (rendered via DPR-aware QPdfDocument.render when rotated)
        self._rotation_supported = True
        self.rotate_ccw_btn = QPushButton("")
        self.rotate_ccw_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.rotate_ccw_btn.setAutoDefault(False)
        self.rotate_ccw_btn.setToolTip(tr("Rotate 90° Counter-Clockwise"))
        self.rotate_ccw_btn.setFixedWidth(32)
        self.rotate_ccw_btn.setStyleSheet(compact_btn_style)
        self.rotate_ccw_btn.clicked.connect(self.rotate_counter_clockwise)
        self.toolbar_layout.addWidget(self.rotate_ccw_btn)

        self.rotate_btn = QPushButton("")
        self.rotate_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.rotate_btn.setAutoDefault(False)
        self.rotate_btn.setToolTip(tr("Rotate 90° Clockwise"))
        self.rotate_btn.setFixedWidth(32)
        self.rotate_btn.setStyleSheet(compact_btn_style)
        self.rotate_btn.clicked.connect(self.rotate_clockwise)
        self.toolbar_layout.addWidget(self.rotate_btn)

        # Theme Selector
        self.theme_combo = QComboBox(self)
        self.theme_combo.addItems([tr("Default Theme"), tr("Sepia Theme"), tr("Night Theme")])
        self.theme_combo.setToolTip(tr("Color Theme"))
        self.theme_combo.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self.toolbar_layout.addWidget(self.theme_combo)

        self.toolbar_layout.addSpacing(6)

        # Zoom Controls
        self.zoom_combo = QComboBox(self)
        self.zoom_combo.setEditable(True)
        self.zoom_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        zoom_presets = ["25%", "50%", "75%", "100%", "125%", "150%", "200%", "300%", tr("Fit width"), tr("Fit height")]
        self.zoom_combo.addItems(zoom_presets)
        fit_w_idx = self.zoom_combo.findText(tr("Fit width"))
        if fit_w_idx >= 0:
            self.zoom_combo.setCurrentIndex(fit_w_idx)
        self.zoom_combo.setCurrentText(tr("Fit width"))
        zoom_tip = tr("Zoom Preset (⌘ + Wheel)") if sys.platform == "darwin" else tr("Zoom Preset (Ctrl + Wheel)")
        self.zoom_combo.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_tip))
        self.zoom_combo.activated.connect(self._on_zoom_combo_activated)
        if self.zoom_combo.lineEdit():
            self.zoom_combo.lineEdit().returnPressed.connect(self._on_zoom_combo_activated)
        self.toolbar_layout.addWidget(self.zoom_combo)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setMinimum(10)
        self.zoom_slider.setMaximum(500)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(80)
        self.zoom_slider.setToolTip(tr("Zoom Slider"))
        self.zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)
        self.toolbar_layout.addWidget(self.zoom_slider)

        self.toolbar_layout.addStretch()

        # Page Navigation
        self.history_back_btn = QPushButton("")
        self.history_back_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.history_back_btn.setAutoDefault(False)
        self.history_back_btn.setToolTip(tr("Jump Back"))
        self.history_back_btn.setEnabled(False)
        self.history_back_btn.setFixedWidth(32)
        self.history_back_btn.setStyleSheet(compact_btn_style)
        self.history_back_btn.clicked.connect(self._nav_history_back)
        self.toolbar_layout.addWidget(self.history_back_btn)

        self.prev_btn = QPushButton("")
        self.prev_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.prev_btn.setAutoDefault(False)
        self.prev_btn.setToolTip(tr("Previous Page"))
        self.prev_btn.setFixedWidth(32)
        self.prev_btn.setStyleSheet(compact_btn_style)
        self.prev_btn.clicked.connect(self._nav_prev)
        self.toolbar_layout.addWidget(self.prev_btn)

        self.page_spin = QSpinBox(self)
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.setFixedWidth(55)
        self.page_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.page_spin.setStyleSheet(
            "QSpinBox { border: 1px solid rgba(0, 0, 0, 0.15); border-radius: 4px; padding: 1px 2px; } "
            f"QSpinBox:focus {{ border: 1.5px solid {accent_fill()}; }} "
            "QSpinBox::up-button, QSpinBox::down-button { width: 0px; height: 0px; border: none; }"
        )
        self.page_spin.editingFinished.connect(self._jump_to_spin_page)
        self.toolbar_layout.addWidget(self.page_spin)

        self.total_lbl = QLabel("/ 0")
        self.toolbar_layout.addWidget(self.total_lbl)

        self.next_btn = QPushButton("")
        self.next_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.next_btn.setAutoDefault(False)
        self.next_btn.setToolTip(tr("Next Page"))
        self.next_btn.setFixedWidth(32)
        self.next_btn.setStyleSheet(compact_btn_style)
        self.next_btn.clicked.connect(self._nav_next)
        self.toolbar_layout.addWidget(self.next_btn)

        self.history_forward_btn = QPushButton("")
        self.history_forward_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.history_forward_btn.setAutoDefault(False)
        self.history_forward_btn.setToolTip(tr("Jump Forward"))
        self.history_forward_btn.setEnabled(False)
        self.history_forward_btn.setFixedWidth(32)
        self.history_forward_btn.setStyleSheet(compact_btn_style)
        self.history_forward_btn.clicked.connect(self._nav_history_forward)
        self.toolbar_layout.addWidget(self.history_forward_btn)

        self.toolbar_layout.addStretch()

        # Search toggle button
        self.search_btn = QPushButton(tr("Search"))
        self.search_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.search_btn.setAutoDefault(False)
        self.search_btn.setCheckable(True)
        search_tip = tr("Search Document (⌘F)") if sys.platform == "darwin" else tr("Search Document (Ctrl+F)")
        self.search_btn.setToolTip(enhance_tooltip_with_dual_shortcuts(search_tip))
        self.search_btn.clicked.connect(self._toggle_search_bar)
        self.toolbar_layout.addWidget(self.search_btn)

        # Print button
        self.print_btn = QPushButton(tr("Print"))
        self.print_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.print_btn.setAutoDefault(False)
        print_tip = tr("Print Document (⌘P)") if sys.platform == "darwin" else tr("Print Document (Ctrl+P)")
        self.print_btn.setToolTip(enhance_tooltip_with_dual_shortcuts(print_tip))
        self.print_btn.clicked.connect(self.print_document)
        self.print_btn.setEnabled(QTPRINT_AVAILABLE)
        self.toolbar_layout.addWidget(self.print_btn)

        # Export / Copy menu button
        self.export_btn = QPushButton(tr("Export"))
        self.export_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.export_btn.setAutoDefault(False)
        self.export_btn.setToolTip(tr("Export Current Page or Copy Selected Text"))
        self.export_menu = QMenu(self.export_btn)
        self.action_copy_selection = QAction(tr("Copy Selected Text"), self)
        self.action_copy_selection.triggered.connect(self.copy_selection)
        self.action_export_png = QAction(tr("Export Page as PNG…"), self)
        self.action_export_png.triggered.connect(lambda: self.export_current_page_png())
        self.action_export_text = QAction(tr("Export Page as Text…"), self)
        self.action_export_text.triggered.connect(lambda: self.export_current_page_text())
        self.export_menu.addAction(self.action_copy_selection)
        self.export_menu.addSeparator()
        self.export_menu.addAction(self.action_export_png)
        self.export_menu.addAction(self.action_export_text)
        self.export_btn.setMenu(self.export_menu)
        self.toolbar_layout.addWidget(self.export_btn)

        # Properties button
        self.props_btn = QPushButton(tr("Info"))
        self.props_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.props_btn.setAutoDefault(False)
        props_tip = tr("Document Properties (⌘I)") if sys.platform == "darwin" else tr("Document Properties (Ctrl+I)")
        self.props_btn.setToolTip(enhance_tooltip_with_dual_shortcuts(props_tip))
        self.props_btn.clicked.connect(self.show_properties)
        self.toolbar_layout.addWidget(self.props_btn)

        self.layout.addWidget(self.toolbar_widget)
        self._toolbar_overflow = OverflowController(self.toolbar_widget)

    def _setup_sidebar(self) -> None:
        """Create multi-tab collapsible sidebar containing bookmarks, thumbnails, and search results."""
        self.sidebar_widget = QWidget(self)
        sidebar_layout = QVBoxLayout(self.sidebar_widget)
        sidebar_layout.setContentsMargins(*insets("xs"))
        sidebar_layout.setSpacing(space("xs"))

        # Tab selector buttons
        tab_btn_container = QWidget(self.sidebar_widget)
        tab_btn_layout = QHBoxLayout(tab_btn_container)
        tab_btn_layout.setContentsMargins(0, 0, 0, 0)
        tab_btn_layout.setSpacing(space("xxs"))

        self.tab_group = QButtonGroup(self)
        self.btn_tab_bookmarks = QPushButton(tr("Bookmarks"), tab_btn_container)
        self.btn_tab_thumbnails = QPushButton(tr("Thumbnails"), tab_btn_container)
        self.btn_tab_search = QPushButton(tr("Search"), tab_btn_container)

        self.btn_tab_details = QPushButton(tr("Details"), tab_btn_container)

        for btn in (self.btn_tab_bookmarks, self.btn_tab_thumbnails, self.btn_tab_search, self.btn_tab_details):
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.tab_group.addButton(btn)
            tab_btn_layout.addWidget(btn)

        self.btn_tab_bookmarks.setChecked(True)
        self.btn_tab_bookmarks.clicked.connect(lambda: self.sidebar_stack.setCurrentIndex(0))
        self.btn_tab_thumbnails.clicked.connect(lambda: self.sidebar_stack.setCurrentIndex(1))
        self.btn_tab_search.clicked.connect(lambda: self.sidebar_stack.setCurrentIndex(2))
        self.btn_tab_details.clicked.connect(lambda: self.sidebar_stack.setCurrentIndex(3))

        sidebar_layout.addWidget(tab_btn_container)

        # Stacked pages
        self.sidebar_stack = QStackedWidget(self.sidebar_widget)

        # Tab 0: Bookmarks TreeView
        self.bookmark_view = QTreeView(self.sidebar_stack)
        self.bookmark_view.setHeaderHidden(True)
        self.bookmark_view.setAlternatingRowColors(True)
        self.bookmark_model = QPdfBookmarkModel(self)
        self.bookmark_view.setModel(self.bookmark_model)
        self.bookmark_view.activated.connect(self._bookmark_activated)
        self.sidebar_stack.addWidget(self.bookmark_view)

        # Tab 1: Thumbnails List
        self.thumbnail_list = PdfThumbnailList(self.sidebar_stack)
        self.thumbnail_list.pageSelected.connect(self._on_thumbnail_page_selected)
        self.sidebar_stack.addWidget(self.thumbnail_list)

        # Tab 2: Search Results List
        self.search_results_list = QListWidget(self.sidebar_stack)
        self.search_results_list.setAlternatingRowColors(True)
        self.search_results_list.setWordWrap(True)
        self.search_results_list.itemClicked.connect(self._on_search_result_clicked)
        self.sidebar_stack.addWidget(self.search_results_list)

        # Tab 3: Attachments, annotations, and form fields
        self.details_view = PdfDetailsView(self.sidebar_stack)
        self.details_view.page_requested.connect(self._on_thumbnail_page_selected)
        self.sidebar_stack.addWidget(self.details_view)

        sidebar_layout.addWidget(self.sidebar_stack, stretch=1)
        self.sidebar_widget.hide()

    def _setup_search_bar(self) -> None:
        """Create bottom floating search bar with navigation and counter."""
        self.search_bar_widget = QFrame(self)
        self.search_bar_widget.setFrameShape(QFrame.Shape.StyledPanel)
        self.search_bar_widget.setStyleSheet("""
            QFrame {
                background-color: palette(window);
                border-top: 1px solid palette(mid);
                padding: 2px;
            }
        """)
        search_layout = QHBoxLayout(self.search_bar_widget)
        search_layout.setContentsMargins(*insets("md", "xs"))
        search_layout.setSpacing(space("sm"))

        self.search_lbl = QLabel(tr("Find:"), self.search_bar_widget)
        search_layout.addWidget(self.search_lbl)

        self.search_input = QLineEdit(self.search_bar_widget)
        self.search_input.setPlaceholderText(tr("Search text in PDF..."))
        self.search_input.setMinimumWidth(200)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.search_input.returnPressed.connect(self.find_next)
        search_layout.addWidget(self.search_input)

        self.search_count_lbl = QLabel(self.search_bar_widget)
        self.search_count_lbl.setStyleSheet(f"color: palette(placeholder-text); font-size: {font_px('caption')}px;")
        search_layout.addWidget(self.search_count_lbl)

        self.find_prev_btn = QPushButton(tr("Find Prev"), self.search_bar_widget)
        self.find_prev_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.find_prev_btn.setEnabled(False)
        self.find_prev_btn.clicked.connect(self.find_prev)
        search_layout.addWidget(self.find_prev_btn)

        self.find_next_btn = QPushButton(tr("Find Next"), self.search_bar_widget)
        self.find_next_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.find_next_btn.setEnabled(False)
        self.find_next_btn.clicked.connect(self.find_next)
        search_layout.addWidget(self.find_next_btn)

        search_layout.addStretch()

        self.close_search_btn = QPushButton("✕", self.search_bar_widget)
        self.close_search_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_search_btn.setFixedWidth(28)
        self.close_search_btn.setStyleSheet("padding: 2px 4px;")
        self.close_search_btn.setToolTip(tr("Close Search Bar (Esc)"))
        self.close_search_btn.clicked.connect(self.hide_search_bar)
        search_layout.addWidget(self.close_search_btn)

        self.layout.addWidget(self.search_bar_widget)
        self.search_bar_widget.hide()

    # ── Loading & Cleanup ────────────────────────────────────────────

    def load(self, filepath: str) -> None:
        """Load a PDF document, handle password protection, and restore state."""
        abs_path = os.path.abspath(filepath)
        if self._is_loaded and self.filepath and self.doc and self.doc.pageCount() > 0 and self.filepath != abs_path:
            self._save_reading_state()

        self._is_loaded = True
        self.filepath = abs_path
        if not QTPDF_AVAILABLE or not self.doc:
            return
        self._open_timer.stop()
        self._sidebar_timer.stop()
        self._prerender_timer.stop()
        self._dismiss_covers()
        self._page_cache.set_document(None)
        self.details_view.set_document("")
        self._text_picker.clear()
        self._results_timer.stop()
        for view in (self.view, self.view_right):
            forget_layout(view)

        try:
            st = os.stat(self.filepath)
            if not stat.S_ISREG(st.st_mode):
                self.doc.close()
                self.thumbnail_list.setDocument(None)
                self.page_spin.setMaximum(1)
                self.total_lbl.setText("/ 0")
                return
        except OSError:
            self.doc.close()
            self.thumbnail_list.setDocument(None)
            self.page_spin.setMaximum(1)
            self.total_lbl.setText("/ 0")
            return

        if st.st_size > self.DEFER_OPEN_BYTES:
            self.loading_page.explain(tr("Loading…"), can_retry=False)
            self.view_stack.setCurrentWidget(self.loading_page)
            self._open_timer.start(0)
        else:
            self._open_document()

    def _open_document(self) -> None:
        """Parse the document and show its first page."""
        if self.doc is None:
            return
        for holder in (
            self.view,
            self.view_right,
            self.search_model,
            self.link_model,
        ):
            if holder is not None and holder.document() is not self.doc:
                holder.setDocument(self.doc)

        cached_pw = _SESSION_PASSWORDS.get(self.filepath, "")
        self.doc.setPassword(cached_pw)
        self.doc.load(self.filepath)

        # Check password protection / error
        if self.doc.error() == QPdfDocument.Error.IncorrectPassword:
            if cached_pw:
                _SESSION_PASSWORDS.pop(self.filepath, None)
                self.doc.setPassword("")
            self._handle_password_prompt(initial_error=bool(cached_pw))

        total = self.doc.pageCount()
        self.page_spin.setMaximum(total if total > 0 else 1)
        self.total_lbl.setText(f"/ {total}")

        self._clear_selection()
        self._rotation_angle = 0
        self.view_stack.setCurrentWidget(self.views_container)

        # Reset default zoom before restoring saved per-file reading state
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)

        # Restore saved reading progress
        self._page_cache.set_document(self.doc)
        self._restore_reading_state()
        self._schedule_prerender()
        self._sidebar_timer.start(0)

    def _populate_sidebar(self) -> None:
        """Fill the bookmark tree and the thumbnail strip once the first page is up."""
        if self.doc is None or self.bookmark_model is None:
            return
        if self.bookmark_model.document() is not self.doc:
            self.bookmark_model.setDocument(self.doc)
        if self.bookmark_model.rowCount() > 0:
            self.bookmark_view.expandToDepth(0)
        # Lazy until visible, with off-thread Retina rendering.
        effective_pw = _SESSION_PASSWORDS.get(self.filepath, "")
        self.thumbnail_list.setDocument(self.doc, filepath=self.filepath, password=effective_pw)
        self.thumbnail_list.setCurrentPage(self.nav.currentPage())
        self.details_view.set_document(self.filepath, self.doc.password())

    def _handle_password_prompt(self, initial_error: bool = False) -> None:
        """Prompt user with a reused password dialog and optionally remember for session."""
        filename = os.path.basename(self.filepath)
        dlg = PdfPasswordDialog(filename=filename, parent=self)
        if initial_error:
            dlg.show_error(tr("Incorrect password. Please try again."))

        try:
            self._run_password_prompt(dlg)
        finally:
            _safe_delete_later(dlg)

    def _run_password_prompt(self, dlg: "PdfPasswordDialog") -> None:
        """Loop on *dlg* until the document opens or the user cancels."""
        while self.doc.error() == QPdfDocument.Error.IncorrectPassword:
            if dlg.exec() == PdfPasswordDialog.DialogCode.Accepted:
                password = dlg.get_password()
                remember = dlg.is_remember_requested()
                self.doc.setPassword(password)
                self.doc.load(self.filepath)
                if self.doc.error() == QPdfDocument.Error.IncorrectPassword:
                    dlg.show_error(tr("Incorrect password. Please try again."))
                else:
                    if remember and password:
                        _SESSION_PASSWORDS[self.filepath] = password
                    break
            else:
                # User cancelled
                break

    def cleanup(self) -> None:
        """Save state and release document resources."""
        super().cleanup()
        if QTPDF_AVAILABLE:
            self._open_timer.stop()
            self._sidebar_timer.stop()
            self._prerender_timer.stop()
            self._results_timer.stop()
            self.details_view.set_document("")
            self._text_picker.clear()
            for view in (self.view, self.view_right):
                forget_layout(view)
            self._dismiss_covers()
            self._page_cache.set_document(None)
        self._save_reading_state()
        self._clear_selection()
        if hasattr(self, 'thumbnail_list') and self.thumbnail_list:
            self.thumbnail_list.setDocument(None)
        for holder in (
            getattr(self, "view", None),
            getattr(self, "view_right", None),
            getattr(self, "search_model", None),
            getattr(self, "link_model", None),
            getattr(self, "bookmark_model", None),
        ):
            if holder is not None:
                holder.setDocument(None)
        if hasattr(self, "rotated_left_lbl") and self.rotated_left_lbl is not None:
            self.rotated_left_lbl.clear()
        if hasattr(self, "rotated_right_lbl") and self.rotated_right_lbl is not None:
            self.rotated_right_lbl.clear()
        if hasattr(self, "search_results_list") and self.search_results_list is not None:
            self.search_results_list.clear()
        if self.doc:
            self.doc.close()

    # ── State Persistence ────────────────────────────────────────────

    def _get_doc_key(self) -> str:
        """Generate unique config key for current file."""
        if not self.filepath:
            return ""
        return "pdf_state_" + hashlib.md5(self.filepath.encode("utf-8")).hexdigest()[:12]

    def _save_reading_state(self) -> None:
        """Save current reading position, zoom, and theme to Config with 100-entry LRU cap."""
        key = self._get_doc_key()
        if not key or not self.doc or self.doc.pageCount() <= 0:
            return

        state = stamp_pdf_state({
            "page": self.nav.currentPage() if self.nav else 0,
            "zoom_factor": self.view.zoomFactor() if self.view else 1.0,
            "zoom_mode": self.view.zoomMode().value if self.view else 0,
            "dual_mode": bool(self.toggle_dual_btn.isChecked()),
            "dual_cover_offset": bool(self._dual_cover_offset),
            "right_to_left": self._right_to_left,
            "page_mode": bool(self.toggle_page_mode_btn.isChecked()),
            "theme": self._current_theme,
            "sidebar_visible": bool(self.toggle_bookmarks_btn.isChecked()),
            "sidebar_tab": self.sidebar_stack.currentIndex(),
        })
        cfg = Config()
        cfg.set("viewer", key, state)
        prune_pdf_state_entries(cfg, max_entries=MAX_PDF_STATE_ENTRIES)

    def _restore_reading_state(self) -> None:
        """Restore saved reading position, zoom, and theme from Config."""
        key = self._get_doc_key()
        if not key:
            return
        state = Config().get("viewer", key, default={})
        if not isinstance(state, dict):
            return

        if state.get("sidebar_visible", False):
            self.toggle_bookmarks_btn.setChecked(True)
            self.sidebar_widget.show()
            tab_idx = state.get("sidebar_tab", 0)
            if tab_idx == 0:
                self.btn_tab_bookmarks.setChecked(True)
            elif tab_idx == 1:
                self.btn_tab_thumbnails.setChecked(True)
            elif tab_idx == 2:
                self.btn_tab_search.setChecked(True)
            elif tab_idx == 3:
                self.btn_tab_details.setChecked(True)
            self.sidebar_stack.setCurrentIndex(tab_idx)
        else:
            self.toggle_bookmarks_btn.setChecked(False)
            self.sidebar_widget.hide()

        saved_theme = state.get("theme", "normal")
        theme_map = {"normal": 0, "sepia": 1, "night": 2}
        if saved_theme in theme_map:
            self.theme_combo.setCurrentIndex(theme_map[saved_theme])

        self._dual_cover_offset = bool(state.get("dual_cover_offset", False))
        if hasattr(self, "toggle_cover_offset_btn"):
            self.toggle_cover_offset_btn.setChecked(self._dual_cover_offset)

        self.set_right_to_left(bool(state.get("right_to_left", False)))

        if state.get("dual_mode", False) and not self.toggle_dual_btn.isChecked():
            self.toggle_dual_btn.setChecked(True)
            self._toggle_dual_mode()

        if state.get("page_mode", False) and not self.toggle_page_mode_btn.isChecked():
            self.toggle_page_mode_btn.setChecked(True)
            self._toggle_page_mode()

        zoom_mode_val = state.get("zoom_mode")
        zoom_factor = state.get("zoom_factor")
        if zoom_mode_val == QPdfView.ZoomMode.FitToWidth.value:
            self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self._on_zoom_changed(self.view.zoomFactor())
        elif zoom_mode_val == QPdfView.ZoomMode.FitInView.value:
            self.view.setZoomMode(QPdfView.ZoomMode.FitInView)
            self.view_right.setZoomMode(QPdfView.ZoomMode.FitInView)
            self._on_zoom_changed(self.view.zoomFactor())
        elif (
            zoom_mode_val == QPdfView.ZoomMode.Custom.value
            and isinstance(zoom_factor, (int, float))
            and 0.1 <= float(zoom_factor) <= 5.0
        ):
            self._apply_zoom_factor(float(zoom_factor))
            self._on_zoom_changed(float(zoom_factor))

        page = state.get("page", 0)
        if isinstance(page, int) and 0 <= page < self.doc.pageCount():
            self.nav.jump(page, QPointF(), self.nav.currentZoom())

    # ── Sidebar & Bookmarks Slots ────────────────────────────────────

    def _toggle_sidebar(self) -> None:
        if self.toggle_bookmarks_btn.isChecked():
            self.sidebar_widget.show()
        else:
            self.sidebar_widget.hide()

    def _bookmark_activated(self, index: QModelIndex) -> None:
        try:
            page = index.data(int(QPdfBookmarkModel.Role.Page))
            if page is not None and isinstance(page, int):
                self.nav.jump(page, QPointF(), self.nav.currentZoom())
        except Exception as exc:  # Bookmark without a valid page: stay put.
            _log.debug("Failed to navigate to PDF bookmark: %s", exc)

    def _on_thumbnail_page_selected(self, page: int) -> None:
        if 0 <= page < self.doc.pageCount():
            self.nav.jump(page, QPointF(), self.nav.currentZoom())

    # ── Search Implementation ────────────────────────────────────────

    def _toggle_search_bar(self) -> None:
        if self.search_btn.isChecked():
            self.show_search_bar()
        else:
            self.hide_search_bar()

    def show_search_bar(self) -> None:
        """Show and focus search input (triggered by Ctrl+F or toolbar)."""
        self.search_bar_widget.show()
        self.search_btn.setChecked(True)
        self.search_input.setFocus()
        self.search_input.selectAll()

    def hide_search_bar(self) -> None:
        """Hide search bar and clear focus."""
        self.search_bar_widget.hide()
        self.search_btn.setChecked(False)
        self.view.setFocus()

    def get_search_widget(self) -> QWidget | None:
        return self.search_bar_widget

    def close_search_bar(self) -> None:
        self.hide_search_bar()

    def reset_search(self) -> None:
        self.hide_search_bar()
        self.search_input.clear()

    def focus_content(self) -> None:
        self.view.setFocus()

    def _on_search_text_changed(self, text: str) -> None:
        self._search_current_index = -1
        self._results_timer.stop()
        self.search_results_list.clear()
        if self.search_model:
            self.search_model.setSearchString(text.strip())

    def _on_search_count_changed(self) -> None:
        """Update match counter and populate sidebar search list."""
        if not self.search_model:
            return
        count = self.search_model.count()
        has_results = count > 0

        self.find_prev_btn.setEnabled(has_results)
        self.find_next_btn.setEnabled(has_results)

        query = self.search_input.text().strip()
        if not query:
            self.search_count_lbl.setText("")
            self.search_results_list.clear()
            return

        if count == 0:
            self.search_count_lbl.setText(tr("No matches"))
            self.search_results_list.clear()
        else:
            self.search_count_lbl.setText(safe_tr("%d matches", count))
            # Qt reports every page it has searched; the list does not have to follow each time.
            if self.search_results_list.count() < self.MAX_LISTED_RESULTS and not self._results_timer.isActive():
                if self.search_results_list.count() == 0:
                    self._list_search_results()
                self._results_timer.start()

    def _list_search_results(self) -> None:
        query = self.search_input.text().strip()
        if self.search_model and query:
            self._populate_search_results_list(query, self.search_model.count())

    def _populate_search_results_list(self, query: str, count: int) -> None:
        """Populate sidebar search tab with match snippets."""
        self.search_results_list.clear()
        for index in range(min(count, self.MAX_LISTED_RESULTS)):
            link: QPdfLink = self.search_model.resultAtIndex(index)
            if not link or not link.isValid():
                continue
            before, after = tidy_context(link.contextBefore()), tidy_context(link.contextAfter())
            snippet = f"p.{link.page() + 1}: …{before[-self.RESULT_CONTEXT:]}[{query}]{after}…"
            item = QListWidgetItem(snippet, self.search_results_list)
            item.setToolTip(snippet)
            item.setData(Qt.ItemDataRole.UserRole, index)

    def _on_search_result_clicked(self, item: QListWidgetItem) -> None:
        idx = item.data(Qt.ItemDataRole.UserRole)
        if idx is not None and 0 <= idx < self.search_model.count():
            self._search_current_index = idx
            self._jump_to_search_result(idx)

    def find_next(self) -> None:
        """Find next occurrence (F3)."""
        if not self.search_model or self.search_model.count() == 0:
            return
        count = self.search_model.count()
        self._search_current_index = (self._search_current_index + 1) % count
        self._jump_to_search_result(self._search_current_index)

    def find_prev(self) -> None:
        """Find previous occurrence (Shift+F3)."""
        if not self.search_model or self.search_model.count() == 0:
            return
        count = self.search_model.count()
        self._search_current_index = (self._search_current_index - 1) % count
        self._jump_to_search_result(self._search_current_index)

    def _jump_to_search_result(self, index: int) -> None:
        """Navigate to specific search match index."""
        if not self.search_model or not (0 <= index < self.search_model.count()):
            return

        self.view.setCurrentSearchResultIndex(index)
        if hasattr(self, 'view_right'):
            self.view_right.setCurrentSearchResultIndex(index)

        link: QPdfLink = self.search_model.resultAtIndex(index)
        if link and link.isValid():
            page = link.page()
            loc = link.location()
            self.nav.jump(page, loc, self.nav.currentZoom())

        count = self.search_model.count()
        self.search_count_lbl.setText(f"[{index + 1} / {count}]")

        # Sync sidebar list selection
        if index < self.search_results_list.count():
            self.search_results_list.setCurrentRow(index)

    # ── Navigation Slots ─────────────────────────────────────────────

    def _get_page_step(self) -> int:
        return 2 if (self.toggle_dual_btn.isChecked() and self.toggle_page_mode_btn.isChecked()) else 1

    def _nav_prev(self) -> None:
        curr = self.nav.currentPage()
        step = self._get_page_step()
        if curr >= step:
            self.nav.jump(curr - step, QPointF(), self.nav.currentZoom())
        elif curr > 0:
            self.nav.jump(0, QPointF(), self.nav.currentZoom())

    def _nav_next(self) -> None:
        curr = self.nav.currentPage()
        step = self._get_page_step()
        if curr + step < self.doc.pageCount():
            self.nav.jump(curr + step, QPointF(), self.nav.currentZoom())
        elif curr < self.doc.pageCount() - 1:
            self.nav.jump(self.doc.pageCount() - 1, QPointF(), self.nav.currentZoom())

    def _nav_history_back(self) -> None:
        if self.nav and self.nav.backAvailable():
            self.nav.back()

    def _nav_history_forward(self) -> None:
        if self.nav and self.nav.forwardAvailable():
            self.nav.forward()

    def _update_history_buttons(self) -> None:
        if self.nav:
            self.history_back_btn.setEnabled(self.nav.backAvailable())
            self.history_forward_btn.setEnabled(self.nav.forwardAvailable())

    def _jump_to_spin_page(self) -> None:
        target = self.page_spin.value() - 1
        if 0 <= target < self.doc.pageCount():
            self.nav.jump(target, QPointF(), self.nav.currentZoom())

    def _on_page_changed(self, page: int) -> None:
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(page + 1)
        self.page_spin.blockSignals(False)
        self.thumbnail_list.setCurrentPage(page)
        if not self._drag_active and self.toggle_page_mode_btn.isChecked():
            self._clear_selection()  # in continuous mode the selected page is still there
        self._sync_pages()
        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()
        else:
            self._cover_page_flip(page)
        self._schedule_prerender()

    # ── Pages rendered ahead ─────────────────────────────────────────

    def _schedule_prerender(self, *_args: object) -> None:
        if self._is_loaded:
            self._prerender_timer.start(60)

    def _visible_pages(self, page: int) -> tuple[int, Optional[int]]:
        """Pages of the left and right view when *page* is current."""
        if self.toggle_dual_btn.isChecked():
            return compute_dual_spread(page, self.doc.pageCount(), self._dual_cover_offset)
        return page, None

    def _cover_page_flip(self, page: int) -> None:
        """Show the pages rendered ahead while QPdfView renders them again."""
        for cover, visible in zip(self._covers, self._visible_pages(page), strict=True):
            if visible is None:
                cover.dismiss()
            else:
                cover.show_page(visible)

    def _dismiss_covers(self) -> None:
        for cover in self._covers:
            cover.dismiss()

    def _prerender_neighbors(self) -> None:
        """Render the next and previous page (or spread) at the current zoom."""
        if self.doc is None or self._rotation_angle % 360 != 0 or not self.view.isVisible():
            return
        total = self.doc.pageCount()
        current, step = self.nav.currentPage(), self._get_page_step()
        wanted: list[tuple[int, QSize]] = []
        for page in (current + step, current - step):
            if 0 <= page < total:
                for cover, visible in zip(self._covers, self._visible_pages(page), strict=True):
                    if visible is not None:
                        wanted.append((visible, cover.target_size(visible)))
        self._page_cache.request(wanted)

    def release_caches(self) -> None:
        if QTPDF_AVAILABLE:
            self._dismiss_covers()
            self._page_cache.clear()

    # ── Display Modes & Dual View ────────────────────────────────────

    def _toggle_cover_offset(self) -> None:
        self._dual_cover_offset = bool(self.toggle_cover_offset_btn.isChecked())
        self._sync_pages()
        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()

    def set_dual_cover_offset(self, enabled: bool) -> None:
        """Programmatically toggle Dual View cover-page offset."""
        self._dual_cover_offset = bool(enabled)
        if hasattr(self, "toggle_cover_offset_btn"):
            self.toggle_cover_offset_btn.blockSignals(True)
            self.toggle_cover_offset_btn.setChecked(self._dual_cover_offset)
            self.toggle_cover_offset_btn.blockSignals(False)
        self._sync_pages()
        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()

    def set_right_to_left(self, enabled: bool) -> None:
        """Put the first page of each spread on the right, as in Japanese, Arabic or Hebrew books."""
        self._right_to_left = bool(enabled)
        self.toggle_rtl_btn.setChecked(self._right_to_left)
        self._arrange_spread()
        self._dismiss_covers()

    @property
    def reads_right_to_left(self) -> bool:
        return self._right_to_left and self.toggle_dual_btn.isChecked()

    def _arrange_spread(self) -> None:
        """Set the sides of the two views; a cover stands alone where it is in the printed book."""
        mirrored = self.reads_right_to_left
        turns_pages = self.toggle_page_mode_btn.isChecked() or self._rotation_angle % 360 != 0
        if self.toggle_dual_btn.isChecked() and self._dual_cover_offset and turns_pages:
            mirrored ^= self.nav.currentPage() == 0 and self.doc.pageCount() > 1
        direction = QHBoxLayout.Direction.RightToLeft if mirrored else QHBoxLayout.Direction.LeftToRight
        for layout in (self.views_layout, self._rotated_layout):
            if layout.direction() != direction:
                layout.setDirection(direction)

    def _toggle_page_mode(self) -> None:
        if self.toggle_page_mode_btn.isChecked():
            self.view.setPageMode(QPdfView.PageMode.SinglePage)
            self.view_right.setPageMode(QPdfView.PageMode.SinglePage)
        else:
            self.view.setPageMode(QPdfView.PageMode.MultiPage)
            self.view_right.setPageMode(QPdfView.PageMode.MultiPage)
        self._sync_pages()

    def _sync_pages(self) -> None:
        if hasattr(self, "toggle_page_mode_btn"):
            self._arrange_spread()
        if not hasattr(self, 'toggle_dual_btn') or not self.toggle_dual_btn.isChecked():
            if hasattr(self, 'view_right_blank'):
                self.view_right_blank.hide()
            return
        if not self.doc or self.doc.pageCount() <= 0:
            self.view_right.hide()
            self.view_right_blank.show()
            return

        curr = self.nav.currentPage()
        left_page, right_page = compute_dual_spread(curr, self.doc.pageCount(), self._dual_cover_offset)
        if left_page != curr and self.toggle_page_mode_btn.isChecked():
            self.nav.jump(left_page, QPointF(), self.nav.currentZoom())
            return

        if right_page is None:
            # Clear right-hand slot completely on solo cover or unpaired trailing page
            self.view_right.hide()
            self.view_right_blank.show()
        else:
            self.view_right_blank.hide()
            self.view_right.show()
            if self.toggle_page_mode_btn.isChecked():
                self.nav_right.jump(right_page, QPointF(), self.nav_right.currentZoom())

    def _toggle_dual_mode(self) -> None:
        if self.toggle_dual_btn.isChecked():
            self.toggle_cover_offset_btn.show()
            self.toggle_rtl_btn.show()
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._syncing_scroll = True

            if self.toggle_page_mode_btn.isChecked():
                self._sync_pages()
            else:
                self._sync_pages()
                if self.view_right.isVisible():
                    sb_left = self.view.verticalScrollBar()
                    sb_right = self.view_right.verticalScrollBar()
                    total_h = sb_left.maximum() + self.view.viewport().height()
                    page_count = self.doc.pageCount()
                    if page_count > 0:
                        page_h = total_h / page_count
                        sb_right.setValue(int(sb_left.value() + page_h))
            self._syncing_scroll = False
        else:
            self.toggle_cover_offset_btn.hide()
            self.toggle_rtl_btn.hide()
            self._arrange_spread()
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.view_right.hide()
            self.view_right_blank.hide()
        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()

    def _sync_scroll(self) -> None:
        if self._syncing_scroll or not self.toggle_dual_btn.isChecked() or self.toggle_page_mode_btn.isChecked():
            return
        if not self.view_right.isVisible():
            return

        page_count = self.doc.pageCount()
        if page_count <= 0:
            return

        self._syncing_scroll = True
        sb_left = self.view.verticalScrollBar()
        sb_right = self.view_right.verticalScrollBar()

        total_h = sb_left.maximum() + self.view.viewport().height()
        page_h = total_h / page_count

        sender = self.sender()
        if sender == sb_left:
            sb_right.setValue(int(sb_left.value() + page_h))
        elif sender == sb_right:
            sb_left.setValue(int(sb_right.value() - page_h))

        self._syncing_scroll = False

    # ── Zoom & Rotation ──────────────────────────────────────────────

    def zoom_in(self) -> None:
        """Increase zoom by 15% (Ctrl++)."""
        curr = self.view.zoomFactor()
        new_factor = min(5.0, curr + 0.15)
        self._apply_zoom_factor(new_factor)

    def zoom_out(self) -> None:
        """Decrease zoom by 15% (Ctrl+-)."""
        curr = self.view.zoomFactor()
        new_factor = max(0.1, curr - 0.15)
        self._apply_zoom_factor(new_factor)

    def zoom_reset(self) -> None:
        """Reset zoom to Fit to Width (Ctrl+0)."""
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()

    def reset_zoom(self) -> None:
        self.zoom_reset()

    def _apply_zoom_factor(self, factor: float) -> None:
        if self.view.zoomMode() != QPdfView.ZoomMode.Custom:
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.view_right.setZoomMode(QPdfView.ZoomMode.Custom)
        self.view.setZoomFactor(factor)
        self.view_right.setZoomFactor(factor)
        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()

    def rotate_clockwise(self) -> None:
        """Rotate page view 90° clockwise."""
        self._rotation_angle = (self._rotation_angle + 90) % 360
        self._apply_rotation()

    def rotate_counter_clockwise(self) -> None:
        """Rotate page view 90° counter-clockwise."""
        self._rotation_angle = (self._rotation_angle - 90) % 360
        self._apply_rotation()

    def _apply_rotation(self) -> None:
        """Switch to DPR-aware rotated page rendering when rotated, or native QPdfView at 0°."""
        self._clear_selection()
        if self._rotation_angle % 360 == 0:
            self.view_stack.setCurrentWidget(self.views_container)
            return
        self.view_stack.setCurrentWidget(self.rotated_scroll)
        self._render_rotated_view()

    def _render_rotated_view(self) -> None:
        """Render active page (and spread right page in Dual View) at current rotation & DPR."""
        if not self.doc or self.doc.pageCount() <= 0:
            self.rotated_left_lbl.clear()
            self.rotated_right_lbl.hide()
            return
        dpr = max(1.0, float(self.devicePixelRatioF()))
        zoom = max(0.25, float(self.view.zoomFactor() or 1.0))
        curr = self.nav.currentPage() if self.nav else 0
        if self.toggle_dual_btn.isChecked():
            left_page, right_page = compute_dual_spread(curr, self.doc.pageCount(), self._dual_cover_offset)
        else:
            left_page, right_page = curr, None

        left_img = render_pdf_page_image(
            self.doc,
            left_page,
            zoom_factor=zoom,
            rotation_angle=self._rotation_angle,
            dpr=dpr,
            theme=self._current_theme,
        )
        if not left_img.isNull():
            pix = QPixmap.fromImage(left_img)
            pix.setDevicePixelRatio(dpr)
            self.rotated_left_lbl.setPixmap(pix)
        else:
            self.rotated_left_lbl.clear()

        if right_page is not None:
            right_img = render_pdf_page_image(
                self.doc,
                right_page,
                zoom_factor=zoom,
                rotation_angle=self._rotation_angle,
                dpr=dpr,
                theme=self._current_theme,
            )
            if not right_img.isNull():
                rpix = QPixmap.fromImage(right_img)
                rpix.setDevicePixelRatio(dpr)
                self.rotated_right_lbl.setPixmap(rpix)
                self.rotated_right_lbl.show()
            else:
                self.rotated_right_lbl.clear()
                self.rotated_right_lbl.hide()
        else:
            self.rotated_right_lbl.clear()
            self.rotated_right_lbl.hide()

    def _on_zoom_combo_activated(self, index: int = -1) -> None:
        if isinstance(index, int) and 0 <= index < self.zoom_combo.count():
            text = self.zoom_combo.itemText(index).strip()
        else:
            text = self.zoom_combo.currentText().strip()
        if text == tr("Fit width"):
            self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.view_right.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.zoom_combo.blockSignals(True)
            self.zoom_combo.setCurrentText(tr("Fit width"))
            self.zoom_combo.blockSignals(False)
        elif text == tr("Fit height"):
            self.view.setZoomMode(QPdfView.ZoomMode.FitInView)
            self.view_right.setZoomMode(QPdfView.ZoomMode.FitInView)
            self.zoom_combo.blockSignals(True)
            self.zoom_combo.setCurrentText(tr("Fit height"))
            self.zoom_combo.blockSignals(False)
        else:
            try:
                val_str = text.replace('%', '').strip()
                val = float(val_str)
                if val > 0:
                    self._apply_zoom_factor(val / 100.0)
            except ValueError:
                pass

    def _on_zoom_slider_changed(self, value: int) -> None:
        self._apply_zoom_factor(value / 100.0)

    def _on_zoom_changed(self, factor: float) -> None:
        if self.view.zoomMode() == QPdfView.ZoomMode.FitToWidth:
            text = tr("Fit width")
        elif self.view.zoomMode() == QPdfView.ZoomMode.FitInView:
            text = tr("Fit height")
        else:
            text = f"{int(factor * 100)}%"

        self.zoom_combo.blockSignals(True)
        idx = self.zoom_combo.findText(text)
        if idx >= 0:
            self.zoom_combo.setCurrentIndex(idx)
        self.zoom_combo.setCurrentText(text)
        self.zoom_combo.blockSignals(False)

        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(int(factor * 100))
        self.zoom_slider.blockSignals(False)

    # ── Themes (Normal, Sepia, Night) ────────────────────────────────

    def _on_theme_changed(self, index: int) -> None:
        theme_names = ["normal", "sepia", "night"]
        if 0 <= index < len(theme_names):
            self.set_theme(theme_names[index])

    def set_theme(self, theme: str) -> None:
        """Apply reading color theme to viewports (DPR-aware night mode)."""
        self._current_theme = theme
        views = [self.view, self.view_right]

        if theme == "night":
            for v in views:
                effect = DprInvertColorEffect(v)
                v.viewport().setGraphicsEffect(effect)
        elif theme == "sepia":
            for v in views:
                effect = QGraphicsColorizeEffect(v)
                effect.setColor(QColor(112, 66, 20))
                effect.setStrength(0.35)
                v.viewport().setGraphicsEffect(effect)
        else:
            for v in views:
                v.viewport().setGraphicsEffect(None)

        if self._rotation_angle % 360 != 0:
            self._render_rotated_view()

    # ── Selection, Links, Printing & Export ──────────────────────────

    def _overlay_for_view(self, view: Optional[QPdfView]) -> Optional[PdfSelectionOverlay]:
        if view is self.view:
            return getattr(self, "selection_overlay_left", None)
        if view is self.view_right:
            return getattr(self, "selection_overlay_right", None)
        return None

    def _clear_selection(self) -> None:
        self._drag_active = False
        self._drag_moved = False
        self._drag_view = None
        self._drag_page = -1
        self._selected_text = ""
        self._selected_bounds = {}
        self._selected_view = None
        for overlay in (
            getattr(self, "selection_overlay_left", None),
            getattr(self, "selection_overlay_right", None),
        ):
            if overlay is not None:
                overlay.clear_selection()

    def _refresh_selection_overlay(self) -> None:
        if self._selected_view is None or not self._selected_bounds:
            return
        overlay = self._overlay_for_view(self._selected_view)
        if overlay is None:
            return
        overlay.setGeometry(self._selected_view.viewport().rect())
        visible = QRectF(overlay.rect())
        overlay.set_selection_rects([
            rect for page, bounds in self._selected_bounds.items()
            for rect in rects_on_screen(self._selected_view, self.doc, page, bounds) if rect.intersects(visible)])

    def select_text_range(
        self, view: QPdfView, page: int, start_pt: QPointF, end_pt: QPointF, end_page: Optional[int] = None,
    ) -> str:
        """Select the text between two points in PDF units, the second on *end_page* if given, and mark it."""
        if not self.doc or page < 0 or page >= self.doc.pageCount():
            return ""
        return self._show_selection(
            view, self._text_picker.between(page, start_pt, page if end_page is None else end_page, end_pt))

    def _show_selection(self, view: QPdfView, selection: "TextSelection") -> str:
        self._selected_text = selection.text
        self._selected_bounds = selection.bounds
        self._selected_view = view
        for other in (self.view, self.view_right):
            overlay = self._overlay_for_view(other)
            if overlay is not None and (other is not view or not selection.text):
                overlay.clear_selection()
        self._refresh_selection_overlay()
        return selection.text

    @staticmethod
    def _scroll_while_selecting(view: QPdfView, position: QPointF) -> None:
        """Move on when the pointer leaves the view at the top or bottom during a selection."""
        beyond = min(0.0, position.y()) + max(0.0, position.y() - view.viewport().height())
        if beyond:
            bar = view.verticalScrollBar()
            bar.setValue(bar.value() + round(max(-60.0, min(60.0, beyond))))

    def copy_selection(self) -> bool:
        """Copy the currently selected PDF text to the system clipboard."""
        if not self._selected_text:
            return False
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._selected_text)
            return True
        return False

    def activate_link_at(self, page: int, pdf_point: QPointF) -> bool:
        """Activate a PDF link at *pdf_point* on *page* (internal jump or external http/https URL)."""
        link = find_link_at(self.link_model, page, pdf_point)
        if link is None:
            return False
        url = link.url()
        if url.isValid() and url.scheme().lower() in ("http", "https"):
            QDesktopServices.openUrl(url)
            return True
        target_page = link.page()
        if isinstance(target_page, int) and 0 <= target_page < self.doc.pageCount():
            loc = link.location() if hasattr(link, "location") else QPointF()
            zoom = link.zoom() if hasattr(link, "zoom") and link.zoom() > 0 else self.nav.currentZoom()
            self.nav.jump(target_page, loc, zoom)
            return True
        return False

    def print_document(self) -> bool:
        """Open native QPrintDialog and print the loaded PDF document via QPrinter."""
        if not QTPRINT_AVAILABLE or not self.doc or self.doc.pageCount() <= 0:
            return False
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setFromTo(1, self.doc.pageCount())
        dlg = QPrintDialog(printer, self)
        try:
            if dlg.exec() != QPrintDialog.DialogCode.Accepted:
                return False
            return print_pdf_document(self.doc, printer, rotation_angle=self._rotation_angle)
        finally:
            _safe_delete_later(dlg)

    def export_current_page_png(self, dest_path: Optional[str] = None) -> bool:
        """Render the current page to a PNG file respecting current rotation."""
        if not self.doc or self.doc.pageCount() <= 0:
            return False
        page = self.nav.currentPage() if self.nav else 0
        if dest_path is None:
            stem = os.path.splitext(os.path.basename(self.filepath or "document"))[0]
            default_name = f"{stem}_page_{page + 1}.png"
            dest_path, _ = QFileDialog.getSaveFileName(
                self,
                tr("Export Page as PNG"),
                default_name,
                tr("PNG Images (*.png)"),
            )
            if not dest_path:
                return False
        img = render_pdf_page_image(
            self.doc,
            page,
            zoom_factor=1.0,
            rotation_angle=self._rotation_angle,
            dpr=1.0,
            theme="normal",
            dpi_scale=2.0,
        )
        if img.isNull():
            return False
        return bool(img.save(dest_path, "PNG"))

    def export_current_page_text(self, dest_path: Optional[str] = None) -> bool:
        """Extract all text from the current page via QPdfDocument.getAllText() and save as UTF-8 .txt."""
        if not self.doc or self.doc.pageCount() <= 0:
            return False
        page = self.nav.currentPage() if self.nav else 0
        if dest_path is None:
            stem = os.path.splitext(os.path.basename(self.filepath or "document"))[0]
            default_name = f"{stem}_page_{page + 1}.txt"
            dest_path, _ = QFileDialog.getSaveFileName(
                self,
                tr("Export Page as Text"),
                default_name,
                tr("Text Files (*.txt)"),
            )
            if not dest_path:
                return False
        sel = self.doc.getAllText(page)
        text = sel.text() if sel and hasattr(sel, "text") else ""
        try:
            with open(dest_path, "w", encoding="utf-8") as fh:
                fh.write(text)
            return True
        except OSError as exc:
            _log.warning("Failed to export PDF page text to %s: %s", dest_path, exc)
            return False

    # ── Properties Dialog ────────────────────────────────────────────

    def show_properties(self) -> None:
        """Display metadata and document attributes dialog."""
        dlg = PdfPropertiesDialog(self.doc, self.filepath, parent=self)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    # ── Event Filter ─────────────────────────────────────────────────

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if not QTPDF_AVAILABLE:
            return super().eventFilter(obj, event)

        # 0. Escape in search_input closes search bar
        if obj == getattr(self, 'search_input', None) and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape and not self.search_bar_widget.isHidden():
                self.hide_search_bar()
                return True

        # 0b. Mouse text selection & clickable link handling on viewports
        if obj in (self.view.viewport(), self.view_right.viewport()):
            target_view = self.view if obj == self.view.viewport() else self.view_right
            etype = event.type()
            if etype == QEvent.Type.Resize:
                ov = self._overlay_for_view(target_view)
                if ov is not None:
                    ov.setGeometry(target_view.viewport().rect())
                    self._refresh_selection_overlay()
            elif etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                vp_pos = event.position()
                page, pdf_pt = page_at(target_view, self.doc, vp_pos)
                if page >= 0:
                    self._clear_selection()
                    self._drag_active = True
                    self._drag_moved = False
                    self._drag_view = target_view
                    self._drag_page = page
                    self._drag_start_pdf = pdf_pt
                    self._drag_start_vp = vp_pos
            elif etype == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                page, pdf_pt = page_at(target_view, self.doc, event.position())
                if page >= 0:
                    self._clear_selection()
                    self._show_selection(target_view, self._text_picker.word_at(page, pdf_pt))
                    return True
            elif etype == QEvent.Type.MouseMove:
                vp_pos = event.position()
                if self._drag_active and self._drag_view is target_view:
                    dx = vp_pos.x() - self._drag_start_vp.x()
                    dy = vp_pos.y() - self._drag_start_vp.y()
                    if dx * dx + dy * dy >= 16.0:
                        self._drag_moved = True
                    if self._drag_moved:
                        page, pdf_pt = page_at(target_view, self.doc, vp_pos)
                        if page >= 0:
                            self.select_text_range(
                                target_view, self._drag_page, self._drag_start_pdf, pdf_pt, end_page=page)
                            self._scroll_while_selecting(target_view, vp_pos)
                            return True
                elif self.doc and self.doc.pageCount() > 0:
                    page, pdf_pt = page_at(target_view, self.doc, vp_pos)
                    link = find_link_at(self.link_model, page, pdf_pt)
                    target_view.viewport().setCursor(
                        Qt.CursorShape.PointingHandCursor if link is not None else Qt.CursorShape.IBeamCursor
                    )
            elif etype == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                if self._drag_active and self._drag_view is target_view:
                    was_moved = self._drag_moved
                    drag_page = self._drag_page
                    start_pdf = self._drag_start_pdf
                    self._drag_active = False
                    self._drag_moved = False
                    self._drag_view = None
                    if not was_moved and drag_page >= 0:
                        if self.activate_link_at(drag_page, start_pdf):
                            return True

        # 1. Forward bookmark scroll to PDF view
        if obj == self.bookmark_view.viewport():
            if event.type() == QEvent.Type.Wheel:
                new_event = QWheelEvent(
                    event.position(), event.globalPosition(), 
                    event.pixelDelta(), event.angleDelta(), 
                    event.buttons(), event.modifiers(), 
                    event.phase(), event.inverted()
                )
                QCoreApplication.postEvent(self.view.viewport(), new_event)

            elif event.type() == QEvent.Type.KeyPress:
                key = event.key()
                if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                    new_event = QKeyEvent(
                        QEvent.Type.KeyPress, key, event.modifiers(), event.text()
                    )
                    QCoreApplication.postEvent(self.view.viewport(), new_event)
                    return True

        # 2. Control/Meta + Wheel for zoom
        if event.type() == QEvent.Type.Wheel and obj in (self.view.viewport(), self.view_right.viewport()):
            if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
                delta = event.angleDelta().y()
                if delta != 0:
                    current_zoom = self.zoom_slider.value()
                    step = 10 if delta > 0 else -10
                    new_zoom = max(self.zoom_slider.minimum(), min(self.zoom_slider.maximum(), current_zoom + step))
                    self.zoom_slider.setValue(new_zoom)
                return True

        # 3. Single Page wheel handling
        if hasattr(self, 'toggle_page_mode_btn') and self.toggle_page_mode_btn.isChecked():
            if event.type() == QEvent.Type.Wheel and obj in (self.view.viewport(), self.view_right.viewport()):
                delta = event.angleDelta().y()
                view = self.view if obj == self.view.viewport() else self.view_right
                sb = view.verticalScrollBar()

                now = time.time()
                if now - getattr(self, '_last_page_turn', 0) > 0.3:
                    if delta < 0 and sb.value() == sb.maximum():
                        self._nav_next()
                        self._last_page_turn = now
                        return True
                    elif delta > 0 and sb.value() == sb.minimum():
                        self._nav_prev()
                        self._last_page_turn = now
                        return True

        # 4. Forward wheel events from left view to right view in Dual Continuous mode
        if hasattr(self, 'toggle_dual_btn') and self.toggle_dual_btn.isChecked() and not self.toggle_page_mode_btn.isChecked():
            if obj == self.view.viewport() and event.type() == QEvent.Type.Wheel:
                new_event = QWheelEvent(
                    event.position(), event.globalPosition(), 
                    event.pixelDelta(), event.angleDelta(), 
                    event.buttons(), event.modifiers(), 
                    event.phase(), event.inverted()
                )
                QCoreApplication.postEvent(self.view_right.viewport(), new_event)
                return True

        # 5. Page & Dual View Key Navigation
        if event.type() == QEvent.Type.KeyPress and obj in (self.view, self.view_right, self.view.viewport(), self.view_right.viewport()):
            key = event.key()
            if key == Qt.Key.Key_Escape and hasattr(self, 'search_bar_widget') and not self.search_bar_widget.isHidden():
                self.hide_search_bar()
                return True

            is_single_page = hasattr(self, 'toggle_page_mode_btn') and self.toggle_page_mode_btn.isChecked()
            is_dual = hasattr(self, 'toggle_dual_btn') and self.toggle_dual_btn.isChecked()
            if self.reads_right_to_left:
                key = {Qt.Key.Key_Left: Qt.Key.Key_Right, Qt.Key.Key_Right: Qt.Key.Key_Left}.get(key, key)

            if is_single_page:
                if key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space, Qt.Key.Key_Right):
                    self._nav_next()
                    return True
                elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_Left):
                    self._nav_prev()
                    return True
            else:
                # In continuous mode, allow Left/Right arrows to flip pages when horizontal scrollbar has no range
                hsb = self.view.horizontalScrollBar()
                if hsb and hsb.maximum() <= hsb.minimum():
                    if key == Qt.Key.Key_Right:
                        self._nav_next()
                        return True
                    elif key == Qt.Key.Key_Left:
                        self._nav_prev()
                        return True

                if is_dual and obj in (self.view, self.view.viewport()) and key in (
                    Qt.Key.Key_PageDown, Qt.Key.Key_PageUp, Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_Down
                ):
                    new_event = QKeyEvent(QEvent.Type.KeyPress, key, event.modifiers(), event.text())
                    QCoreApplication.postEvent(self.view_right, new_event)
                    return True

        return super().eventFilter(obj, event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not QTPDF_AVAILABLE or not getattr(self, 'view', None):
            return
        current_zoom_mode = self.view.zoomMode()
        if current_zoom_mode in (QPdfView.ZoomMode.FitToWidth, QPdfView.ZoomMode.FitInView):
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
            self.view.setZoomMode(current_zoom_mode)
            if hasattr(self, 'view_right'):
                self.view_right.setZoomMode(QPdfView.ZoomMode.Custom)
                self.view_right.setZoomMode(current_zoom_mode)

    # ── i18n Retranslation ───────────────────────────────────────────

    def text_parts(self) -> Iterator[str]:
        for page in range(self.doc.pageCount() if self.doc else 0):
            yield self.doc.getAllText(page).text()

    def summary_lines(self) -> list[str]:
        if not self.doc or self.doc.pageCount() <= 0:
            return []
        field = QPdfDocument.MetaDataField
        facts = [
            (tr("Title:"), self.doc.metaData(field.Title)), (tr("Author:"), self.doc.metaData(field.Author)),
            (tr("Subject:"), self.doc.metaData(field.Subject)), (tr("Page Count:"), self.doc.pageCount())]
        return [f"{label} {value}" for label, value in facts if value]

    def retranslate_ui(self) -> None:
        """Re-apply translations to all UI widgets."""
        if hasattr(self, 'toggle_bookmarks_btn'):
            self.toggle_bookmarks_btn.setText(tr("Sidebar"))
            self.toggle_bookmarks_btn.setToolTip(tr("Toggle Sidebar (Bookmarks, Thumbnails, Search)"))
        if hasattr(self, 'toggle_dual_btn'):
            self.toggle_dual_btn.setText(tr("Dual View"))
            self.toggle_dual_btn.setToolTip(tr("Two-Page Spread View"))
        if hasattr(self, 'toggle_cover_offset_btn'):
            self.toggle_cover_offset_btn.setText(tr("Cover Offset"))
            self.toggle_cover_offset_btn.setToolTip(tr("Display Page 1 Solo as Book Cover in Dual View"))
        if hasattr(self, 'toggle_page_mode_btn'):
            self.toggle_page_mode_btn.setText(tr("Single Page"))
            self.toggle_page_mode_btn.setToolTip(tr("Toggle Single Page / Continuous Scroll"))
        if hasattr(self, 'rotate_ccw_btn'):
            self.rotate_ccw_btn.setToolTip(tr("Rotate 90° Counter-Clockwise"))
        if hasattr(self, 'rotate_btn'):
            self.rotate_btn.setToolTip(tr("Rotate 90° Clockwise"))
        if hasattr(self, 'print_btn'):
            self.print_btn.setText(tr("Print"))
            print_tip = tr("Print Document (⌘P)") if sys.platform == "darwin" else tr("Print Document (Ctrl+P)")
            self.print_btn.setToolTip(enhance_tooltip_with_dual_shortcuts(print_tip))
        if hasattr(self, 'export_btn'):
            self.export_btn.setText(tr("Export"))
            self.export_btn.setToolTip(tr("Export Current Page or Copy Selected Text"))
        if hasattr(self, 'action_copy_selection'):
            self.action_copy_selection.setText(tr("Copy Selected Text"))
        if hasattr(self, 'action_export_png'):
            self.action_export_png.setText(tr("Export Page as PNG…"))
        if hasattr(self, 'action_export_text'):
            self.action_export_text.setText(tr("Export Page as Text…"))
        if hasattr(self, 'theme_combo'):
            self.theme_combo.setItemText(0, tr("Default Theme"))
            self.theme_combo.setItemText(1, tr("Sepia Theme"))
            self.theme_combo.setItemText(2, tr("Night Theme"))
            self.theme_combo.setToolTip(tr("Color Theme"))
        if hasattr(self, 'btn_tab_bookmarks'):
            self.btn_tab_bookmarks.setText(tr("Bookmarks"))
        if hasattr(self, 'btn_tab_thumbnails'):
            self.btn_tab_thumbnails.setText(tr("Thumbnails"))
        if hasattr(self, 'toggle_rtl_btn'):
            self.toggle_rtl_btn.setText(tr("Right to Left"))
        if hasattr(self, 'btn_tab_search'):
            self.btn_tab_search.setText(tr("Search"))
            self.btn_tab_details.setText(tr("Details"))
            self.details_view.retranslate_ui()
        if hasattr(self, 'prev_btn'):
            self.prev_btn.setToolTip(tr("Previous Page"))
        if hasattr(self, 'next_btn'):
            self.next_btn.setToolTip(tr("Next Page"))
        if hasattr(self, 'history_back_btn'):
            self.history_back_btn.setToolTip(tr("Jump Back"))
        if hasattr(self, 'history_forward_btn'):
            self.history_forward_btn.setToolTip(tr("Jump Forward"))
        if hasattr(self, 'page_spin'):
            self.page_spin.setToolTip(tr("Page Number"))
        if hasattr(self, 'zoom_combo'):
            zoom_tip = tr("Zoom Preset (⌘ + Wheel)") if sys.platform == "darwin" else tr("Zoom Preset (Ctrl + Wheel)")
            self.zoom_combo.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_tip))
            for i in range(self.zoom_combo.count()):
                t = self.zoom_combo.itemText(i)
                if "%" not in t:
                    if i == self.zoom_combo.count() - 2:
                        self.zoom_combo.setItemText(i, tr("Fit width"))
                    elif i == self.zoom_combo.count() - 1:
                        self.zoom_combo.setItemText(i, tr("Fit height"))
        if hasattr(self, 'zoom_slider'):
            self.zoom_slider.setToolTip(tr("Zoom Slider"))
        if hasattr(self, 'search_btn'):
            self.search_btn.setText(tr("Search"))
            search_tip = tr("Search Document (⌘F)") if sys.platform == "darwin" else tr("Search Document (Ctrl+F)")
            self.search_btn.setToolTip(enhance_tooltip_with_dual_shortcuts(search_tip))
        if hasattr(self, 'props_btn'):
            self.props_btn.setText(tr("Info"))
            props_tip = tr("Document Properties (⌘I)") if sys.platform == "darwin" else tr("Document Properties (Ctrl+I)")
            self.props_btn.setToolTip(enhance_tooltip_with_dual_shortcuts(props_tip))
        if hasattr(self, 'search_lbl'):
            self.search_lbl.setText(tr("Find:"))
        if hasattr(self, 'search_input'):
            self.search_input.setPlaceholderText(tr("Search text in PDF..."))
        if hasattr(self, 'find_prev_btn'):
            self.find_prev_btn.setText(tr("Find Prev"))
        if hasattr(self, 'find_next_btn'):
            self.find_next_btn.setText(tr("Find Next"))
        if hasattr(self, 'close_search_btn'):
            self.close_search_btn.setToolTip(tr("Close Search Bar (Esc)"))
