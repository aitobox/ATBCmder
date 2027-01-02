"""SpreadsheetPanel — High-performance spreadsheet viewer for CSV, TSV, XLSX, and XLS."""
from __future__ import annotations

import codecs
import csv
import logging
import os
import re
import stat
import threading
import warnings
import zipfile
from array import array
from bisect import bisect_left, bisect_right
from typing import BinaryIO, Callable, Iterator, Optional, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QFont, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .column_filter_bar import ColumnFilterBar
from .csv_model import SAMPLE_ROWS, CsvTableModel
from .csv_rows import CsvFormat, CsvRows, index_rows
from .html_zoom import ZOOM_STEPS
from .iwork_quicklook import (
    QuickLookPreviewWidget,
    cleanup_temp_dir,
    extract_iwork_preview,
    missing_iwork_preview_message,
)
from .data_table import ignore_selection
from .job_bar import JobBar
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ViewerSearchBar
from .sheet_filters import Arrangement
from .sheet_model import VirtualSpreadsheetModel, column_letters
from .document_search import compile_query
from .spreadsheet_helpers import (
    WorkbookLoadRunnable,
    close_reader,
    SelectionStats,
    compute_selection_stats,
    export_sheet,
    format_stat_number,
)
from .workbook_reader import (
    FORMULA_EXTENSIONS,
    WORKBOOK_EXTENSIONS,
    Formulas,
    MissingReaderError,
    WorkbookReader,
    format_cell_value as format_cell_value,
    open_workbook,
    read_formulas,
    xls_cell_text as xls_cell_text,
)
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)

#: What Qt calls QWIDGETSIZE_MAX.
_UNLIMITED_WIDTH = (1 << 24) - 1
_SNIFF_BYTES = 16384
_SNIFF_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "latin1")


#: Largest single CSV field accepted (the stdlib default of 128 KiB rejects
#: legitimate exports with long text cells).
CSV_FIELD_LIMIT = 64 * 1024 * 1024


def raise_csv_field_limit() -> int:
    """Raise ``csv.field_size_limit`` to CSV_FIELD_LIMIT (never lowering it)."""
    current = csv.field_size_limit()
    if current < CSV_FIELD_LIMIT:
        csv.field_size_limit(CSV_FIELD_LIMIT)
    return csv.field_size_limit()


def sniff_encoding(sample: bytes, truncated: bool) -> str:
    """Guess the text encoding of *sample*, the first bytes of a file.

    When *truncated* is set the sample may end inside a multibyte character,
    so an incomplete trailing sequence is not treated as a decoding error.
    """
    if sample.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    for enc in _SNIFF_ENCODINGS:
        try:
            codecs.getincrementaldecoder(enc)().decode(sample, final=not truncated)
        except UnicodeDecodeError:
            continue
        return enc
    return "latin1"


def sniff_csv_format(sample: bytes, is_tsv: bool) -> CsvFormat:
    """Guess encoding and delimiter from *sample*, which may hold one byte more than needed."""
    encoding = sniff_encoding(sample[:_SNIFF_BYTES], len(sample) > _SNIFF_BYTES)
    if is_tsv:
        return CsvFormat(encoding, "\t")
    try:
        text = sample[:_SNIFF_BYTES].decode(encoding, errors="ignore")
        return CsvFormat(encoding, csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter)
    except csv.Error:
        return CsvFormat(encoding)


#: Selection as (first row, last row, first column, last column).
Block = tuple[int, int, int, int]
#: Cells found by a search: their rows and their columns.
Matches = tuple[array, array]


def find_cells(rows: Iterator[tuple[int, Sequence[str]]], pattern: re.Pattern[str]) -> Matches:
    found_rows, found_columns = array("Q"), array("L")
    for number, row in rows:
        for column, cell in enumerate(row):
            if pattern.search(cell):
                found_rows.append(number)
                found_columns.append(column)
    return found_rows, found_columns


class SpreadsheetPanel(BaseViewerPanel):
    """Panel providing grid spreadsheet view for CSV, TSV, XLSX, XLSM, XLSB, XLS, ODS, and Apple Numbers files."""

    SUPPORTED_EXTENSIONS = frozenset({
        ".csv", ".tsv", ".xlsx", ".xlsm", ".xltx", ".xltm", ".xlsb", ".xls", ".xlt", ".ods", ".numbers",
    })
    REQUIRED_PACKAGES = ["openpyxl"]
    MAX_SEARCH_ROWS: int = 200_000

    CAPABILITIES = (
        ViewerCapabilities.SEARCH
        | ViewerCapabilities.SEARCH_OPTIONS
        | ViewerCapabilities.ZOOM
        | ViewerCapabilities.EDIT_HANDOFF
    )

    ROW_HEIGHT = 24
    #: Size cap for workbooks, which are parsed as a whole.
    MAX_WORKBOOK_SIZE: int = 50 * 1024 * 1024
    ASYNC_LOAD_THRESHOLD: int = 256 * 1024
    #: Formulas of workbooks up to this size are read along with the values.
    INLINE_FORMULA_BYTES: int = 32 * 1024
    FORMULA_DELAY_MS: int = 100
    SEARCH_DEBOUNCE_MS: int = 200
    #: Larger CSV files stay on disk; an index tells where their rows are.
    INDEX_CSV_BYTES: int = 5 * 1024 * 1024
    #: Larger selections are summed up and copied on a worker.
    SYNC_CELLS: int = 20_000
    #: The clipboard gets no more cells than this.
    MAX_COPIED_CELLS: int = 5_000_000

    #: Emitted once a workbook finishes loading (sync or async).
    workbook_loaded = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._reader: Optional[WorkbookReader] = None
        self._formula_cache: dict[str, Formulas] = {}
        self._sheet_job = PanelJobSlot(self)
        self._formula_job = PanelJobSlot(self, priority=-5)
        self._index_job = PanelJobSlot(self)
        self._search_job = PanelJobSlot(self)
        self._stats_job = PanelJobSlot(self)
        self._copy_job = PanelJobSlot(self)
        self._export_job = PanelJobSlot(self)
        self._sort: Optional[tuple[int, bool]] = None
        #: Matches of the last search in a file on disk, and what was searched for.
        self._matches: Optional[tuple[object, Matches]] = None
        #: Lets the table paint before the formulas are read.
        self._formula_timer = QTimer(self)
        self._formula_timer.setSingleShot(True)
        self._formula_timer.setInterval(self.FORMULA_DELAY_MS)
        self._formula_timer.timeout.connect(self._start_formula_job)
        self._show_formulas: bool = False
        self._freeze_row1: bool = False
        self._freeze_col1: bool = False
        self._zoom_percent = 100
        self._frozen_row_view: Optional[QTableView] = None
        self._frozen_col_view: Optional[QTableView] = None
        self._load_generation: int = 0
        self._load_cancel: Optional[threading.Event] = None
        self._load_jobs: dict[int, QObject] = {}
        self.async_load_threshold: int = self.ASYNC_LOAD_THRESHOLD
        self._updating_theme: bool = False
        self._theme_connected: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 0a. Tools bar: Freeze, Values/Formulas, Filter, Sort, Export
        self.tools_bar = QWidget(self)
        self.tools_bar.setObjectName("SpreadsheetToolsBar")
        tools_layout = QHBoxLayout(self.tools_bar)
        tools_layout.setContentsMargins(*insets("sm", "xs"))
        tools_layout.setSpacing(space("xs"))

        self.toggle_formulas_btn = QPushButton(tr("Formulas"), self.tools_bar)
        self.toggle_formulas_btn.setCheckable(True)
        self.toggle_formulas_btn.setChecked(False)
        self.toggle_formulas_btn.setToolTip(tr("Toggle Between Evaluated Values and Formulas"))
        self.toggle_formulas_btn.clicked.connect(self._on_toggle_formulas)
        tools_layout.addWidget(self.toggle_formulas_btn)

        self.freeze_row_btn = QPushButton(tr("Freeze Row 1"), self.tools_bar)
        self.freeze_row_btn.setCheckable(True)
        self.freeze_row_btn.setChecked(False)
        self.freeze_row_btn.setToolTip(tr("Freeze First Row While Scrolling"))
        self.freeze_row_btn.clicked.connect(self._on_toggle_freeze_row)
        tools_layout.addWidget(self.freeze_row_btn)

        self.freeze_col_btn = QPushButton(tr("Freeze Col A"), self.tools_bar)
        self.freeze_col_btn.setCheckable(True)
        self.freeze_col_btn.setChecked(False)
        self.freeze_col_btn.setToolTip(tr("Freeze First Column While Scrolling"))
        self.freeze_col_btn.clicked.connect(self._on_toggle_freeze_col)
        tools_layout.addWidget(self.freeze_col_btn)

        self.sort_asc_btn = QPushButton(tr("Sort A→Z"), self.tools_bar)
        self.sort_asc_btn.setToolTip(tr("Sort Active Column Ascending"))
        self.sort_asc_btn.clicked.connect(lambda: self.sort_active_column(ascending=True))
        tools_layout.addWidget(self.sort_asc_btn)

        self.sort_desc_btn = QPushButton(tr("Sort Z→A"), self.tools_bar)
        self.sort_desc_btn.setToolTip(tr("Sort Active Column Descending"))
        self.sort_desc_btn.clicked.connect(lambda: self.sort_active_column(ascending=False))
        tools_layout.addWidget(self.sort_desc_btn)

        self.filter_edit = QLineEdit(self.tools_bar)
        self.filter_edit.setPlaceholderText(tr("Filter rows…"))
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setMaximumWidth(200)
        self.filter_edit.textChanged.connect(self._on_filter_text_changed)
        tools_layout.addWidget(self.filter_edit)
        # Typing filters after a short pause: a large file is read for every new filter.
        self._filter_debounce = QTimer(self)
        self._filter_debounce.setSingleShot(True)
        self._filter_debounce.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._filter_debounce.timeout.connect(self._arrange)

        self.column_filters_btn = QPushButton(tr("Column Filters"), self.tools_bar)
        self.column_filters_btn.setCheckable(True)
        self.column_filters_btn.toggled.connect(self._on_column_filters_toggled)
        tools_layout.addWidget(self.column_filters_btn)

        tools_layout.addStretch()

        self.export_btn = QPushButton(tr("Export"), self.tools_bar)
        self.export_btn.setToolTip(tr("Export Active Sheet as CSV, JSON, or Markdown"))
        self.export_menu = QMenu(self.export_btn)
        self.action_export_csv = QAction(tr("Export as CSV…"), self)
        self.action_export_csv.triggered.connect(lambda: self.export_active_sheet("csv"))
        self.action_export_json = QAction(tr("Export as JSON…"), self)
        self.action_export_json.triggered.connect(lambda: self.export_active_sheet("json"))
        self.action_export_md = QAction(tr("Export as Markdown…"), self)
        self.action_export_md.triggered.connect(lambda: self.export_active_sheet("markdown"))
        self.export_menu.addAction(self.action_export_csv)
        self.export_menu.addAction(self.action_export_json)
        self.export_menu.addAction(self.action_export_md)
        self.export_btn.setMenu(self.export_menu)
        tools_layout.addWidget(self.export_btn)

        layout.addWidget(self.tools_bar)

        self.column_filter_bar = ColumnFilterBar(self)
        self.column_filter_bar.filters_changed.connect(self._arrange)
        self.column_filter_bar.clear_requested.connect(self.clear_filters)
        self.column_filter_bar.hide()
        layout.addWidget(self.column_filter_bar)

        # 0b. Formula bar
        self.formula_bar = QWidget(self)
        self.formula_bar.setObjectName("SpreadsheetFormulaBar")
        fb_layout = QHBoxLayout(self.formula_bar)
        fb_layout.setContentsMargins(*insets("sm", "xxs"))
        fb_layout.setSpacing(space("xs"))

        self.cell_ref_label = QLabel("—", self.formula_bar)
        self.cell_ref_label.setMinimumWidth(48)
        self.cell_ref_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fb_layout.addWidget(self.cell_ref_label)

        self.formula_fx_label = QLabel("fx", self.formula_bar)
        fb_layout.addWidget(self.formula_fx_label)

        self.formula_edit = QLineEdit(self.formula_bar)
        self.formula_edit.setReadOnly(True)
        self.formula_edit.setPlaceholderText(tr("Cell formula or value"))
        fb_layout.addWidget(self.formula_edit, stretch=1)

        layout.addWidget(self.formula_bar)

        # 1. Error / Notification banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ErrorBanner")
        banner_layout = QHBoxLayout(self.error_banner)
        banner_layout.setContentsMargins(*insets("md", "xs"))
        self.error_label = QLabel(self.error_banner)
        banner_layout.addWidget(self.error_label)
        banner_layout.addStretch()
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Central Content Stack: Table View | QuickLook Preview (.numbers)
        self.content_stack = QStackedWidget(self)

        self.table_view = QTableView(self.content_stack)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table_view.horizontalHeader().sectionDoubleClicked.connect(self._on_header_double_clicked)
        self.table_view.horizontalHeader().sectionResized.connect(self._sync_frozen_geometries)
        self.table_view.horizontalHeader().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_view.horizontalHeader().customContextMenuRequested.connect(self._show_header_menu)
        self.table_view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table_view.verticalHeader().setDefaultSectionSize(self.ROW_HEIGHT)
        self.table_view.horizontalScrollBar().valueChanged.connect(self._sync_frozen_scroll)
        self.table_view.verticalScrollBar().valueChanged.connect(self._sync_frozen_scroll)
        self.table_view.installEventFilter(self)
        self.content_stack.addWidget(self.table_view)

        self.ql_preview = QuickLookPreviewWidget(self.content_stack)
        self.content_stack.addWidget(self.ql_preview)

        layout.addWidget(self.content_stack, stretch=1)

        self.job_bar = JobBar(self)
        self.job_bar.cancelled.connect(self._export_job.cancel)
        layout.addWidget(self.job_bar)

        # 3. Bottom Bar: Sheet Tabs, Live Selection Statistics, and Status
        self.bottom_bar = QWidget(self)
        self.bottom_bar.setObjectName("SpreadsheetBottomBar")
        bottom_bar_layout = QHBoxLayout(self.bottom_bar)
        bottom_bar_layout.setContentsMargins(*insets("xs", "xxs"))
        bottom_bar_layout.setSpacing(space("md"))

        self.tab_bar = QTabBar(self.bottom_bar)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.currentChanged.connect(self._on_sheet_tab_changed)
        bottom_bar_layout.addWidget(self.tab_bar)

        bottom_bar_layout.addStretch()
        self.stats_label = QLabel(self.bottom_bar)
        self.stats_label.setObjectName("SpreadsheetStatsLabel")
        bottom_bar_layout.addWidget(self.stats_label)

        self.status_label = QLabel(self.bottom_bar)
        bottom_bar_layout.addWidget(self.status_label)

        layout.addWidget(self.bottom_bar)

        # 4. Search bar (Ctrl+F)
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        # Typing re-searches after a short pause instead of on every keystroke.
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._search_debounce.timeout.connect(
            lambda: self._find_cell(self.search_bar.search_input.text(), forward=True))
        self.search_bar.search_text_changed.connect(lambda _t: self._search_debounce.start())
        self.search_bar.options_changed.connect(lambda *_: self._search_debounce.start())
        self.search_bar.find_next_requested.connect(lambda: self._find_cell(self.search_bar.search_input.text(), forward=True))
        self.search_bar.find_prev_requested.connect(lambda: self._find_cell(self.search_bar.search_input.text(), forward=False))
        self.search_bar.closed.connect(self._on_search_closed)
        layout.addWidget(self.search_bar)

        # Shortcuts
        self._copy_shortcut = QShortcut(QKeySequence.StandardKey.Copy, self.table_view)
        self._copy_shortcut.activated.connect(self.copy_selection_to_clipboard)

        self._apply_theme()
        self._connect_theme_signal()

    @property
    def is_loading(self) -> bool:
        return (self._load_generation in self._load_jobs or self._sheet_job.is_running
                or (self._index_job.is_running and not isinstance(self.table_view.model(), CsvTableModel)))

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self) -> None:
        """Apply theme-aware colors to error banner and bottom status bar."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                err_bg, err_border, err_fg = "#3b3016", "#6e5620", "#ffd666"
                bar_bg, bar_border, status_fg = "#1e1e20", "#3a3d42", "#a7a7ad"
            else:
                err_bg, err_border, err_fg = "#fff3cd", "#ffeeba", "#856404"
                bar_bg, bar_border, status_fg = "#fbfbfd", "#d0d7de", "#57606a"

            self.error_banner.setStyleSheet(
                f"QFrame#ErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; padding: 4px; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.bottom_bar.setStyleSheet(
                f"QWidget#SpreadsheetBottomBar {{ background-color: {bar_bg}; border-top: 1px solid {bar_border}; }}"
            )
            self.tools_bar.setStyleSheet(
                f"QWidget#SpreadsheetToolsBar {{ background-color: {bar_bg}; border-bottom: 1px solid {bar_border}; }}"
            )
            self.formula_bar.setStyleSheet(
                f"QWidget#SpreadsheetFormulaBar {{ background-color: {bar_bg}; border-bottom: 1px solid {bar_border}; }}"
            )
            self.stats_label.setStyleSheet(f"color: {status_fg}; font-size: {font_px('caption')}px; background: transparent;")
            self.status_label.setStyleSheet(f"color: {status_fg}; font-size: {font_px('caption')}px; background: transparent;")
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
        self.column_filter_bar.apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def closeEvent(self, event) -> None:
        self._disconnect_theme_signal()
        super().closeEvent(event)

    def _clear_tabs(self) -> None:
        while self.tab_bar.count() > 0:
            self.tab_bar.removeTab(0)

    def load(self, filepath: str, *, async_load: Optional[bool] = None) -> None:
        """Load tabular data from CSV, TSV, XLSX, XLSM, XLS, ODS, or Apple Numbers."""
        self.filepath = filepath
        self.cleanup()
        self._connect_theme_signal()
        self._is_loaded = True
        self._load_generation += 1
        gen = self._load_generation
        self.error_banner.hide()
        self._clear_tabs()
        self.status_label.setText("")
        self.stats_label.setText("")
        self.cell_ref_label.setText("—")
        self.formula_edit.clear()
        self._forget_arrangement()
        self.column_filters_btn.setChecked(False)
        self.content_stack.setCurrentWidget(self.table_view)

        ext = os.path.splitext(filepath)[1].lower()
        if ext == ".numbers":
            self._load_numbers(filepath)
            return

        if os.path.lexists(filepath):
            try:
                st = os.stat(filepath)
                if not stat.S_ISREG(st.st_mode):
                    self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                    self._load_empty_model()
                    return
            except OSError:  # Let the workbook loader report its own error.
                pass

        if ext in WORKBOOK_EXTENSIONS:
            try:
                size = os.path.getsize(filepath)
            except OSError:
                size = 0
            if size > self.MAX_WORKBOOK_SIZE:
                # Workbooks are parsed as a whole; CSV/TSV stream and have no cap.
                self._show_error(safe_tr(
                    "This workbook is too large to preview (%.0f MB; limit %.0f MB).",
                    size / (1024 * 1024), self.MAX_WORKBOOK_SIZE / (1024 * 1024)))
                self._load_empty_model()
                return
            use_async = (
                async_load
                if async_load is not None
                else (size >= self.async_load_threshold)
            )
            if use_async and size > 0:
                self._start_async_workbook_load(filepath, ext, gen)
                return

        try:
            if ext in {".csv", ".tsv"}:
                self._load_csv(filepath, ext == ".tsv")
            elif ext in WORKBOOK_EXTENSIONS:
                self._load_workbook(filepath, ext)
            else:
                self._load_csv(filepath, False)
            if not self._index_job.is_running:
                self.workbook_loaded.emit()
        except Exception as e:
            self._show_load_error(e)

    def _show_load_error(self, error: object) -> None:
        if isinstance(error, zipfile.BadZipFile):
            self._show_error(tr("File is corrupted or not a valid archive."))
        elif isinstance(error, MissingReaderError):
            self._show_error(tr("No installed library can read this spreadsheet format."))
        else:
            self._show_error(safe_tr("Error loading spreadsheet: %s", str(error or "")))
        self._load_empty_model()

    def _load_workbook(self, filepath: str, ext: str) -> None:
        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._load_empty_model()
            return
        self._show_workbook(open_workbook(filepath, ext))

    def _show_workbook(self, reader: WorkbookReader) -> None:
        self._reader = reader
        if not reader.sheet_names:
            self._load_empty_model()
            return
        self.tab_bar.blockSignals(True)
        for name in reader.sheet_names:
            self.tab_bar.addTab(name)
        self.tab_bar.blockSignals(False)
        self._switch_to_sheet(reader.sheet_names[0])

    def _cancel_workbook_load(self) -> None:
        self._load_generation += 1
        if self._load_cancel is not None:
            self._load_cancel.set()
            self._load_cancel = None
        self._load_jobs.clear()
        self._sheet_job.cancel()
        self._formula_timer.stop()
        self._formula_job.cancel()
        self._index_job.cancel()

    def _start_async_workbook_load(self, filepath: str, ext: str, generation: int) -> None:
        self.status_label.setText(tr("Loading workbook…"))
        cancel_ev = threading.Event()
        self._load_cancel = cancel_ev
        job = WorkbookLoadRunnable(filepath, ext, generation, cancel=cancel_ev)
        job.signals.finished.connect(
            self._on_async_workbook_loaded, Qt.ConnectionType.QueuedConnection
        )
        self._load_jobs[generation] = job.signals
        QThreadPool.globalInstance().start(job)

    def _on_async_workbook_loaded(
        self,
        generation: int,
        filepath: str,
        reader_obj: object,
        error: object,
    ) -> None:
        self._load_jobs.pop(generation, None)
        reader = reader_obj if isinstance(reader_obj, WorkbookReader) else None
        if generation != self._load_generation or filepath != self.filepath or not self._is_loaded:
            close_reader(reader)
            return
        if error is not None or reader is None:
            close_reader(reader)
            self._show_load_error(error)
        else:
            self._show_workbook(reader)
        self.workbook_loaded.emit()

    def _load_numbers(self, filepath: str) -> None:
        """Load an Apple Numbers (.numbers) ZIP archive or package bundle via QuickLook preview."""
        if not os.path.exists(filepath):
            self._show_error(tr("File is corrupted or not a valid archive."))
            self._load_empty_model()
            return
        if not os.path.isdir(filepath):
            try:
                st = os.stat(filepath)
                if not stat.S_ISREG(st.st_mode):
                    self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                    self._load_empty_model()
                    return
            except OSError:
                self._load_empty_model()
                return

        result = extract_iwork_preview(filepath)
        if result is None:
            self._show_error(missing_iwork_preview_message(tr("No embedded QuickLook preview found in this Numbers document.")))
            self._load_empty_model()
            return

        ok = self.ql_preview.show_preview(
            result.preview_path, kind=result.kind, temp_dir=result.temp_dir
        )
        if ok:
            self.content_stack.setCurrentWidget(self.ql_preview)
            self.status_label.setText(tr("Apple Numbers preview"))
            self.workbook_loaded.emit()
        else:
            cleanup_temp_dir(result.temp_dir)
            self._show_error(tr("Unable to display embedded Numbers preview."))
            self._load_empty_model()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _on_header_double_clicked(self, logical_index: int) -> None:
        """Auto-fit clicked column with bounds [60px, 600px]."""
        self.table_view.resizeColumnToContents(logical_index)
        w = self.table_view.columnWidth(logical_index)
        if w < 60:
            self.table_view.setColumnWidth(logical_index, 60)
        elif w > 600:
            self.table_view.setColumnWidth(logical_index, 600)

    def _on_model_load_error(self, message: str) -> None:
        """Surface unexpected iterator failures from VirtualSpreadsheetModel."""
        self._show_error(safe_tr("Error loading spreadsheet: %s", message))

    def _detach_frozen_views(self) -> None:
        for fv in (self._frozen_row_view, self._frozen_col_view):
            if fv is not None:
                fv.setModel(None)
                fv.hide()

    def _ensure_frozen_row_view(self) -> QTableView:
        if self._frozen_row_view is None:
            fv = QTableView(self.table_view)
            fv.setObjectName("FrozenRowView")
            fv.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            fv.horizontalHeader().hide()
            fv.verticalHeader().hide()
            fv.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            fv.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            fv.setFrameShape(QFrame.Shape.NoFrame)
            fv.setStyleSheet("QTableView#FrozenRowView { border-bottom: 2px solid palette(mid); }")
            self._frozen_row_view = fv
        return self._frozen_row_view

    def _ensure_frozen_col_view(self) -> QTableView:
        if self._frozen_col_view is None:
            fv = QTableView(self.table_view)
            fv.setObjectName("FrozenColView")
            fv.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            fv.horizontalHeader().hide()
            fv.verticalHeader().hide()
            fv.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            fv.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            fv.setFrameShape(QFrame.Shape.NoFrame)
            fv.setStyleSheet("QTableView#FrozenColView { border-right: 2px solid palette(mid); }")
            self._frozen_col_view = fv
        return self._frozen_col_view

    def _sync_frozen_views(self) -> None:
        model = self.table_view.model()
        sel_model = self.table_view.selectionModel()
        if not isinstance(model, VirtualSpreadsheetModel) or model.rowCount() == 0 or model.columnCount() == 0:
            self._detach_frozen_views()
            return

        if self._freeze_row1:
            fv = self._ensure_frozen_row_view()
            if fv.model() is not model:
                old_sel = fv.selectionModel()
                fv.setModel(model)
                if sel_model is not None:
                    fv.setSelectionModel(sel_model)
                if old_sel is not None and old_sel is not sel_model and old_sel.parent() is fv:
                    old_sel.deleteLater()
            fv.verticalScrollBar().setValue(0)  # its height shows one row
            fv.show()
        elif self._frozen_row_view is not None:
            self._frozen_row_view.setModel(None)
            self._frozen_row_view.hide()

        if self._freeze_col1:
            fv = self._ensure_frozen_col_view()
            if fv.model() is not model:
                old_sel = fv.selectionModel()
                fv.setModel(model)
                if sel_model is not None:
                    fv.setSelectionModel(sel_model)
                if old_sel is not None and old_sel is not sel_model and old_sel.parent() is fv:
                    old_sel.deleteLater()
            for c in range(model.columnCount()):
                fv.setColumnHidden(c, c != 0)
            fv.show()
        elif self._frozen_col_view is not None:
            self._frozen_col_view.setModel(None)
            self._frozen_col_view.hide()

        self._sync_frozen_geometries()
        self._sync_frozen_scroll()

    def _sync_frozen_geometries(self, *_args: object) -> None:
        model = self.table_view.model()
        if not isinstance(model, VirtualSpreadsheetModel):
            return
        vp_geo = self.table_view.viewport().geometry()
        if self._frozen_row_view is not None and self._freeze_row1 and model.rowCount() > 0:
            row_h = max(20, self.table_view.rowHeight(0))
            self._frozen_row_view.setGeometry(vp_geo.x(), vp_geo.y(), vp_geo.width(), row_h + 2)
            for c in range(min(model.columnCount(), 100)):
                self._frozen_row_view.setColumnWidth(c, self.table_view.columnWidth(c))
            self._frozen_row_view.setRowHeight(0, row_h)
            self._frozen_row_view.raise_()
        if self._frozen_col_view is not None and self._freeze_col1 and model.columnCount() > 0:
            col_w = max(40, self.table_view.columnWidth(0))
            self._frozen_col_view.setGeometry(vp_geo.x(), vp_geo.y(), col_w + 2, vp_geo.height())
            self._frozen_col_view.setColumnWidth(0, col_w)
            self._frozen_col_view.verticalHeader().setDefaultSectionSize(
                self.table_view.verticalHeader().defaultSectionSize())
            self._frozen_col_view.raise_()

    def _sync_frozen_scroll(self, *_args: object) -> None:
        if self._frozen_row_view is not None and self._freeze_row1:
            self._frozen_row_view.horizontalScrollBar().setValue(
                self.table_view.horizontalScrollBar().value()
            )
        if self._frozen_col_view is not None and self._freeze_col1:
            self._frozen_col_view.verticalScrollBar().setValue(
                self.table_view.verticalScrollBar().value()
            )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.table_view and event.type() == QEvent.Type.Resize:
            self._sync_frozen_geometries()
        return super().eventFilter(watched, event)

    def _on_toggle_freeze_row(self) -> None:
        self.set_freeze_row1(self.freeze_row_btn.isChecked())

    def set_freeze_row1(self, enabled: bool) -> None:
        self._freeze_row1 = bool(enabled)
        self.freeze_row_btn.blockSignals(True)
        self.freeze_row_btn.setChecked(self._freeze_row1)
        self.freeze_row_btn.blockSignals(False)
        self._sync_frozen_views()

    def _on_toggle_freeze_col(self) -> None:
        self.set_freeze_col1(self.freeze_col_btn.isChecked())

    def set_freeze_col1(self, enabled: bool) -> None:
        self._freeze_col1 = bool(enabled)
        self.freeze_col_btn.blockSignals(True)
        self.freeze_col_btn.setChecked(self._freeze_col1)
        self.freeze_col_btn.blockSignals(False)
        self._sync_frozen_views()

    def _on_toggle_formulas(self) -> None:
        self.set_show_formulas(self.toggle_formulas_btn.isChecked())

    def set_show_formulas(self, show: bool) -> None:
        """Toggle between evaluated Values and raw Formulas in the spreadsheet grid."""
        self._show_formulas = bool(show)
        self.toggle_formulas_btn.blockSignals(True)
        self.toggle_formulas_btn.setChecked(self._show_formulas)
        self.toggle_formulas_btn.blockSignals(False)
        model = self.table_view.model()
        if isinstance(model, VirtualSpreadsheetModel):
            model.set_show_formulas(self._show_formulas)
        self._update_formula_bar()

    # -- filters and order -------------------------------------------------

    def _sheet(self) -> Optional[VirtualSpreadsheetModel]:
        model = self.table_view.model()
        return model if isinstance(model, VirtualSpreadsheetModel) else None

    def _arrangement(self) -> Arrangement:
        return Arrangement(self.filter_edit.text(), self.column_filter_bar.filters, self._sort)

    def _forget_arrangement(self) -> None:
        self._filter_debounce.stop()
        self._sort = None
        self.column_filter_bar.reset()
        self.filter_edit.blockSignals(True)
        self.filter_edit.clear()
        self.filter_edit.blockSignals(False)

    def _arrange(self) -> None:
        """Filter and sort the sheet on show."""
        self._filter_debounce.stop()
        if model := self._sheet():
            model.arrange(self._arrangement())

    def _on_arranged(self) -> None:
        self._matches = None
        self._sync_frozen_views()
        self._update_status()

    def _on_busy_changed(self, busy: bool) -> None:
        if busy:
            self.status_label.setText(tr("Loading…"))
        else:
            self._update_status()

    def sort_active_column(self, *, ascending: bool = True, column: Optional[int] = None) -> None:
        """Sort by *column*, by default the current one. The same order again restores the file order."""
        model = self._sheet()
        if model is None or model.columnCount() == 0 or (isinstance(model, CsvTableModel) and not model.can_sort):
            return
        wanted = (max(0, self.table_view.currentIndex().column()) if column is None else column, ascending)
        self._sort = None if wanted == self._sort else wanted
        self._arrange()

    def _on_filter_text_changed(self, _text: str) -> None:
        self._filter_debounce.start()

    def apply_row_filter(self, query: str) -> None:
        """Show only rows with *query* in any cell (an empty query shows all rows)."""
        self.filter_edit.setText(query)
        self._arrange()

    def clear_filters(self) -> None:
        """Show all rows in file order."""
        self._forget_arrangement()
        self._arrange()

    def _on_column_filters_toggled(self, shown: bool) -> None:
        self._sync_filter_columns()
        self.column_filter_bar.setVisible(shown)

    def _sync_filter_columns(self) -> None:
        model = self._sheet()
        if model is not None and self.column_filters_btn.isChecked():
            self.column_filter_bar.set_columns(model.header_cells(), model.columnCount())

    def filter_column(self, column: int) -> None:
        """Open the column filters for *column*."""
        self.column_filters_btn.setChecked(True)
        self.column_filter_bar.start_filter(column)

    def build_header_menu(self, column: int) -> QMenu:
        menu = QMenu(self)
        model = self._sheet()
        can_sort = not isinstance(model, CsvTableModel) or model.can_sort
        for title, enabled, slot in (
            (tr("Sort A→Z"), can_sort, lambda: self.sort_active_column(ascending=True, column=column)),
            (tr("Sort Z→A"), can_sort, lambda: self.sort_active_column(ascending=False, column=column)),
            (tr("Filter"), True, lambda: self.filter_column(column)),
        ):
            action = menu.addAction(title)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _checked=False, run=slot: run())
        return menu

    def _show_header_menu(self, position: QPoint) -> None:
        header = self.table_view.horizontalHeader()
        column = header.logicalIndexAt(position)
        if column >= 0:
            self.build_header_menu(column).exec(header.mapToGlobal(position))

    # -- export ------------------------------------------------------------

    def export_active_sheet(self, fmt: str, dest_path: Optional[str] = None) -> bool:
        """Export the shown rows as CSV, JSON, or Markdown; a large CSV file is written on a worker."""
        model = self._sheet()
        if model is None:
            return False
        fmt = "markdown" if fmt.lower() == "md" else fmt.lower()
        choices = {
            "csv": (".csv", tr("CSV Files (*.csv)"), tr("Export Sheet as CSV")),
            "json": (".json", tr("JSON Files (*.json)"), tr("Export Sheet as JSON")),
            "markdown": (".md", tr("Markdown Files (*.md)"), tr("Export Sheet as Markdown")),
        }
        if fmt not in choices:
            return False
        suffix, file_filter, title = choices[fmt]

        if dest_path is None:
            stem = os.path.splitext(os.path.basename(self.filepath or "sheet"))[0]
            tab_idx = self.tab_bar.currentIndex()
            sheet_suffix = f"_{self.tab_bar.tabText(tab_idx)}" if tab_idx >= 0 else ""
            default_name = f"{stem}{sheet_suffix}{suffix}"
            dest_path, _ = QFileDialog.getSaveFileName(self, title, default_name, file_filter)
            if not dest_path:
                return False
        target = dest_path
        if os.path.exists(target) and os.path.exists(self.filepath) and os.path.samefile(target, self.filepath):
            # Its rows are read while they are written.
            self._show_error(safe_tr("Cannot copy file '%s' onto itself", os.path.basename(target)))
            return False

        model.fetch_all()
        columns = model.columnCount()
        shown = [range(model.rowCount())]
        if not isinstance(model, CsvTableModel):
            try:
                export_sheet(fmt, (row for _, row in model.walk_shown(shown, lambda: None)), columns, target)
            except OSError as exc:
                self._on_export_failed(exc)
                return False
            return True

        def work(context: JobContext) -> int:
            written = 0

            def rows() -> Iterator[list[str]]:
                nonlocal written
                for _, row in model.walk_shown(shown, context.check):
                    yield row
                    written += 1
                    if written % 50_000 == 0:
                        context.publish(written)

            export_sheet(fmt, rows(), columns, target)
            return written

        self.job_bar.show_progress(tr("Exporting…"))
        self._export_job.start(
            work,
            on_partial=lambda count: self.job_bar.show_progress(f"{tr('Exporting…')}  {count:,}"),
            on_done=lambda count: self.job_bar.show_outcome(safe_tr("Exported %d rows", count)),
            on_error=self._on_export_failed)
        return True

    def _on_export_failed(self, error: Exception) -> None:
        self.job_bar.reset()
        self._show_error(safe_tr("Failed to export sheet: %s", str(error)))

    def _set_model(self, model: Optional[VirtualSpreadsheetModel]) -> None:
        """Replace the view's model and release this panel's retired resources."""
        old_model = self.table_view.model()
        if old_model is model:
            return
        old_selection = self.table_view.selectionModel()

        # Detach frozen overlays first so no view holds a dangling reference.
        self._detach_frozen_views()

        # Detach main view: Qt does not delete replaced models/selection models.
        self.table_view.setModel(model)
        if old_selection is not None and old_selection.parent() is self.table_view:
            old_selection.deleteLater()
        if isinstance(old_model, VirtualSpreadsheetModel) and old_model.parent() is self:
            # Models created by this panel are not shared with other views.
            old_model.close()
            old_model.deleteLater()

        if isinstance(model, VirtualSpreadsheetModel):
            model.set_show_formulas(self._show_formulas)
            model.load_error.connect(self._on_model_load_error)
            model.arranged.connect(self._on_arranged)
            if isinstance(model, CsvTableModel):
                ignore_selection(self.table_view.horizontalHeader(), model)
                model.busy_changed.connect(self._on_busy_changed)
            if model.last_error:
                self._on_model_load_error(model.last_error)

        sel_model = self.table_view.selectionModel()
        if sel_model:
            sel_model.selectionChanged.connect(self._on_selection_changed)
            sel_model.currentChanged.connect(self._on_selection_changed)

        self._matches = None
        for job in (self._search_job, self._stats_job, self._copy_job, self._export_job):
            job.cancel()
        self.job_bar.reset()
        self._auto_fit_columns()
        self._fit_row_numbers(model)
        self._sync_filter_columns()
        self._sync_frozen_views()
        self._update_status()

    def _on_selection_changed(self, selected=None, deselected=None) -> None:
        self._update_status()

    def _update_formula_bar(self, model: Optional[VirtualSpreadsheetModel] = None) -> None:
        if model is None:
            m = self.table_view.model()
            model = m if isinstance(m, VirtualSpreadsheetModel) else None
        if model is None:
            self.cell_ref_label.setText("—")
            self.formula_edit.setText("")
            return
        curr = self.table_view.currentIndex()
        if not curr.isValid():
            sel = self.table_view.selectionModel()
            idxs = sel.selectedIndexes() if sel else []
            curr = idxs[0] if idxs else QModelIndex()
        if not curr.isValid():
            self.cell_ref_label.setText("—")
            self.formula_edit.setText("")
            return
        r, c = curr.row(), curr.column()
        self.cell_ref_label.setText(f"{column_letters(c)}{model.row_number(r) + 1}")
        formula = model.get_formula(r, c)
        if formula:
            self.formula_edit.setText(formula)
        else:
            self.formula_edit.setText(model.cell_text(r, c) or "")

    def _load_empty_model(self) -> None:
        model = VirtualSpreadsheetModel(iter([]), parent=self)
        self._set_model(model)

    def _load_csv(self, filepath: str, is_tsv: bool = False) -> None:
        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._load_empty_model()
            return

        with open(filepath, "rb") as f:
            raw_head = f.read(_SNIFF_BYTES + 1)
        csv_format = sniff_csv_format(raw_head, is_tsv)
        raise_csv_field_limit()
        if (os.path.getsize(filepath) > self.INDEX_CSV_BYTES and b"\n" in raw_head
                and csv_format.encoding != "utf-16"):
            self._index_csv(filepath, csv_format)
            return

        def csv_generator() -> Iterator[list[str]]:
            with open(filepath, "r", encoding=csv_format.encoding, errors="replace", newline="") as f:
                yield from csv.reader(f, delimiter=csv_format.delimiter)

        self._set_model(VirtualSpreadsheetModel(csv_generator(), batch_size=500, parent=self))

    def _index_csv(self, filepath: str, csv_format: CsvFormat) -> None:
        """Show a large file as soon as its first rows are known, and the rest as it is indexed."""
        self.status_label.setText(tr("Loading…"))

        def open_file() -> BinaryIO:
            return open(filepath, "rb")

        def work(context: JobContext) -> int:
            first = True

            def publish(starts: array, end: int) -> None:
                nonlocal first
                blocks: dict[int, list[list[str]]] = {}
                if first:
                    first = False
                    head = CsvRows(open_file, csv_format)
                    head.add(starts, end)
                    blocks = head.load(range(min(len(starts), SAMPLE_ROWS)), context.check)
                context.publish((starts, end, blocks))

            with open_file() as stream:
                return index_rows(stream, csv_format.delimiter, context.check, publish)

        def show(part: tuple[array, int, dict[int, list[list[str]]]]) -> None:
            starts, end, blocks = part
            model = self.table_view.model()
            if isinstance(model, CsvTableModel):
                model.rows.add(starts, end)
                model.rows_added()
                self._fit_row_numbers(model)
                self._show_row_count(model)
                return
            rows = CsvRows(open_file, csv_format)
            rows.add(starts, end)
            rows.store(blocks)
            self._set_model(CsvTableModel(rows, parent=self))

        def finish(_count: int) -> None:
            if not self._arrangement().is_plain:
                self._arrange()  # the first time it did not see all rows
            self._update_status()
            self.workbook_loaded.emit()

        self._index_job.start(work, on_done=finish, on_partial=show, on_error=self._show_load_error)

    def _switch_to_sheet(self, sheet_name: str) -> None:
        """Show *sheet_name*, parsing a large one in the background first."""
        reader = self._reader
        if reader is None:
            return
        self._sheet_job.cancel()
        self._formula_timer.stop()
        self._formula_job.cancel()
        if reader.is_prepared(sheet_name) or self._file_size() < self.async_load_threshold:
            self._show_sheet(sheet_name)
            return
        self.status_label.setText(tr("Loading workbook…"))
        self._sheet_job.start(
            lambda _context: reader.prepare(sheet_name),
            on_done=lambda _result: self._show_sheet(sheet_name),
            on_error=self._show_load_error,
        )

    def _file_size(self) -> int:
        try:
            return os.path.getsize(self.filepath)
        except OSError:  # the size is only a hint
            return 0

    def _show_sheet(self, sheet_name: str) -> None:
        reader = self._reader
        if reader is None:
            return
        model = VirtualSpreadsheetModel(
            reader.rows(sheet_name),
            batch_size=500,
            parent=self,
            formulas=self._formula_cache.get(sheet_name),
            show_formulas=self._show_formulas,
        )
        self._set_model(model)
        if sheet_name not in self._formula_cache:
            self._load_formulas(sheet_name)

    def _load_formulas(self, sheet_name: str) -> None:
        """Add the formulas of the sheet on show; large files are read on a worker."""
        filepath = self.filepath
        ext = os.path.splitext(filepath)[1].lower()
        if ext not in FORMULA_EXTENSIONS:
            return
        if self._file_size() <= self.INLINE_FORMULA_BYTES:
            try:
                formulas = read_formulas(filepath, ext, sheet_name)
            except Exception as exc:  # formulas are an extra; the values are already shown
                _log.debug("Failed to read formulas of %s: %s", sheet_name, exc)
                formulas = {}
            self._on_formulas_ready(sheet_name, formulas)
            return
        self._formula_timer.start()

    def _start_formula_job(self) -> None:
        reader = self._reader
        index = self.tab_bar.currentIndex()
        if reader is None or not 0 <= index < len(reader.sheet_names):
            return
        sheet_name = reader.sheet_names[index]
        filepath = self.filepath
        ext = os.path.splitext(filepath)[1].lower()
        self._formula_job.start(
            lambda context: read_formulas(filepath, ext, sheet_name, check=context.check),
            on_done=lambda formulas: self._on_formulas_ready(sheet_name, formulas),
            on_error=lambda exc: _log.debug("Failed to read formulas of %s: %s", sheet_name, exc),
        )

    def _on_formulas_ready(self, sheet_name: str, formulas: object) -> None:
        if not isinstance(formulas, dict):
            return
        self._formula_cache[sheet_name] = formulas
        model = self.table_view.model()
        if isinstance(model, VirtualSpreadsheetModel):
            model.set_formulas(formulas)
            self._update_formula_bar(model)

    def _on_sheet_tab_changed(self, index: int) -> None:
        if index < 0:
            return
        self._forget_arrangement()
        if self._reader is not None and index < len(self._reader.sheet_names):
            self._switch_to_sheet(self._reader.sheet_names[index])

    def _fit_row_numbers(self, model: Optional[VirtualSpreadsheetModel]) -> None:
        """Make room for the highest row number; Qt only looks at the rows on screen."""
        header = self.table_view.verticalHeader()
        if isinstance(model, CsvTableModel):
            digits = max(4, len(str(len(model.rows))))
            header.setFixedWidth(header.fontMetrics().horizontalAdvance("0" * digits) + 2 * space("sm"))
        else:
            header.setMinimumWidth(0)
            header.setMaximumWidth(_UNLIMITED_WIDTH)

    def _auto_fit_columns(self) -> None:
        """Size columns from a sample of the loaded rows.

        ``resizeColumnToContents`` measures up to 1,000 cells per column, which takes
        longer than reading the file.
        """
        model = self.table_view.model()
        if not isinstance(model, VirtualSpreadsheetModel):
            return
        self.table_view.ensurePolished()  # the theme may bring another font
        metrics = self.table_view.fontMetrics()
        header_metrics = self.table_view.horizontalHeader().fontMetrics()
        padding = 2 * space("sm")
        first = model.index(0, 0)
        if first.isValid() and (text := model.cell_text(0, 0)) and "\n" not in text:
            # What the theme puts around the text.
            hint = self.table_view.sizeHintForIndex(first).width()
            padding = min(40, max(padding, hint - metrics.horizontalAdvance(text) + space("sm")))
        for column in range(min(model.columnCount(), 50)):
            widest = max(
                (metrics.horizontalAdvance(text) for text in model.longest_texts(column)), default=0)
            title = str(model.headerData(column, Qt.Orientation.Horizontal) or "")
            width = max(widest, header_metrics.horizontalAdvance(title)) + padding
            self.table_view.setColumnWidth(column, min(max(width, 60), 300))

    # -- selection ---------------------------------------------------------

    def _selection_blocks(self) -> list[Block]:
        selection = self.table_view.selectionModel()
        if selection is None:
            return []
        return [(r.top(), r.bottom(), r.left(), r.right()) for r in selection.selection() if r.isValid()]

    @staticmethod
    def _cells_of(model: VirtualSpreadsheetModel, blocks: Sequence[Block], check: Callable[[], None]) -> Iterator[str]:
        for top, bottom, left, right in blocks:
            for _row, cells in model.walk_shown([range(top, bottom + 1)], check):
                yield from cells[left:right + 1]

    def _update_status(self, model: Optional[VirtualSpreadsheetModel] = None) -> None:
        """Update formula bar, live selection statistics, and status label."""
        self._stats_job.cancel()
        model = model or self._sheet()
        self._update_formula_bar(model)
        if model is None:
            self.status_label.setText("")
            self.stats_label.setText("")
            return
        base_status = safe_tr("%d rows, %d columns", model.rowCount(), model.columnCount())
        blocks = self._selection_blocks()
        if not blocks:
            self.stats_label.setText("")
            self.status_label.setText(base_status)
            return
        cells = sum((bottom - top + 1) * (right - left + 1) for top, bottom, left, right in blocks)
        if cells <= self.SYNC_CELLS and not isinstance(model, CsvTableModel):
            self._show_stats(cells, compute_selection_stats(self._cells_of(model, blocks, lambda: None)))
        else:
            self.stats_label.setText(f"{tr('Count')}: {cells:,}")
            self._stats_job.start(
                lambda context: compute_selection_stats(self._cells_of(model, blocks, context.check)),
                on_done=lambda stats: self._show_stats(cells, stats))
        top, left = min(block[0] for block in blocks), min(block[2] for block in blocks)
        bottom, right = max(block[1] for block in blocks), max(block[3] for block in blocks)
        first = f"{column_letters(left)}{model.row_number(top) + 1}"
        if cells == 1:
            value = " ".join((model.cell_text(top, left) or "").split())
            shown = f' = "{value[:30]}{"..." if len(value) > 30 else ""}"' if value else ""
            info = safe_tr("Cell %s%s", first, shown)
        else:
            info = safe_tr(
                "Selected %s:%s (%d × %d, %d cells)",
                first, f"{column_letters(right)}{model.row_number(bottom) + 1}",
                bottom - top + 1, right - left + 1, cells)
        self.status_label.setText(f"{info}  |  {base_status}")

    def _show_row_count(self, model: VirtualSpreadsheetModel) -> None:
        """Keep the number of rows current while nothing is selected."""
        if not self._selection_blocks():
            self.status_label.setText(safe_tr("%d rows, %d columns", model.rowCount(), model.columnCount()))

    def _show_stats(self, cells: int, stats: SelectionStats) -> None:
        parts = [(tr("Count"), f"{cells:,}"), (tr("Non-empty"), f"{stats.count:,}")]
        if stats.numeric_count:
            parts += [
                (tr("Sum"), format_stat_number(stats.total)), (tr("Average"), format_stat_number(stats.avg)),
                (tr("Min"), format_stat_number(stats.min_val)), (tr("Max"), format_stat_number(stats.max_val)),
            ]
        self.stats_label.setText("  |  ".join(f"{name}: {value}" for name, value in parts))

    def copy_selection_to_clipboard(self) -> None:
        """Copy the selection as tab-separated values."""
        model, blocks = self._sheet(), self._selection_blocks()
        if model is None or not blocks:
            return
        cells = sum((bottom - top + 1) * (right - left + 1) for top, bottom, left, right in blocks)
        if cells > self.MAX_COPIED_CELLS:
            self._show_error(safe_tr("Selection too large to copy (%d cells)", cells))
            return
        if cells <= self.SYNC_CELLS and not isinstance(model, CsvTableModel):
            QApplication.clipboard().setText(self._selection_text(model, blocks, lambda: None))
            return
        self._copy_job.start(
            lambda context: self._selection_text(model, blocks, context.check),
            on_done=lambda text: QApplication.clipboard().setText(text),
            on_error=lambda error: self._show_error(str(error)))

    def _selection_text(
        self, model: VirtualSpreadsheetModel, blocks: Sequence[Block], check: Callable[[], None],
    ) -> str:
        columns = sorted({column for _t, _b, left, right in blocks for column in range(left, right + 1)})
        place = {column: index for index, column in enumerate(columns)}
        lines: dict[int, list[str]] = {}
        for top, bottom, left, right in blocks:
            for row, cells in model.walk_shown([range(top, bottom + 1)], check):
                line = lines.setdefault(row, [""] * len(columns))
                for column in range(left, min(right + 1, max(len(cells), left))):
                    line[place[column]] = cells[column]
                if self._show_formulas:
                    for column in range(left, right + 1):
                        line[place[column]] = model.get_formula(row, column) or line[place[column]]
        return "\n".join("\t".join(lines[row]) for row in sorted(lines))

    def zoom_in(self) -> None:
        self._set_zoom(next((step for step in ZOOM_STEPS if step > self._zoom_percent), ZOOM_STEPS[-1]))

    def zoom_out(self) -> None:
        self._set_zoom(next((step for step in reversed(ZOOM_STEPS) if step < self._zoom_percent), ZOOM_STEPS[0]))

    def reset_zoom(self) -> None:
        self._set_zoom(100)

    def _set_zoom(self, percent: int) -> None:
        """Scale the text, the rows and the columns of the table."""
        ratio, self._zoom_percent = percent / self._zoom_percent, percent
        if ratio == 1:
            return
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * percent / 100)
        header = self.table_view.horizontalHeader()
        header.blockSignals(True)
        try:
            for column in range(header.count()):
                header.resizeSection(column, max(20, round(header.sectionSize(column) * ratio)))
        finally:
            header.blockSignals(False)
        for view in (self.table_view, self._frozen_row_view, self._frozen_col_view):
            if view is not None:
                view.setFont(font)
        self.table_view.verticalHeader().setDefaultSectionSize(round(self.ROW_HEIGHT * percent / 100))
        self.table_view.viewport().update()
        self._sync_frozen_geometries()

    def show_search_bar(self) -> None:
        """Display bottom search bar for finding text in table cells."""
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.table_view.setFocus()

    def _find_cell(self, text: str, forward: bool = True) -> None:
        """Locate and select matching cells across loaded and lazily buffered rows."""
        self._search_debounce.stop()
        if not text:
            self.search_bar.set_match_info(0, 0)
            return
        try:
            pattern = compile_query(text, case_sensitive=self.search_bar.case_sensitive,
                                    whole_word=self.search_bar.whole_word,
                                    is_regex=self.search_bar.is_regex)
        except re.error as exc:
            self.search_bar.set_match_info(0, 0)
            self.search_bar.set_regex_error(str(exc))
            return

        model = self.table_view.model()
        if not isinstance(model, VirtualSpreadsheetModel):
            self.search_bar.set_match_info(0, 0)
            return

        if isinstance(model, CsvTableModel):
            self._find_in_file(model, pattern, forward)
            return

        # Fetch remaining unloaded rows so search does not miss cells beyond the initial batch.
        before_rows = model.rowCount()
        model.fetch_all(self.MAX_SEARCH_ROWS)
        if model.rowCount() != before_rows:
            self._update_status(model)
        self._go_to_match(find_cells(model.walk_shown([range(model.rowCount())], lambda: None), pattern), forward)

    def _find_in_file(self, model: CsvTableModel, pattern: re.Pattern[str], forward: bool) -> None:
        """Search all shown rows on a worker; the matches are kept for the next step."""
        rows = model.rowCount()
        key = (pattern, rows)
        if self._matches is not None and self._matches[0] == key:
            self._go_to_match(self._matches[1], forward)
            return
        self.status_label.setText(tr("Loading…"))

        def show(matches: Matches) -> None:
            self._matches = (key, matches)
            self._update_status()
            self._go_to_match(matches, forward)

        self._search_job.start(
            lambda context: find_cells(model.walk_shown([range(rows)], context.check), pattern),
            on_done=show, on_error=lambda error: self._show_error(str(error)))

    def _go_to_match(self, matches: Matches, forward: bool) -> None:
        """Select the next match after the current cell, or the previous one, and wrap around."""
        rows, columns = matches
        model = self.table_view.model()
        if not rows or model is None:
            self.search_bar.set_match_info(0, 0)
            return
        current = self.table_view.currentIndex()
        row, column = (current.row(), current.column()) if current.isValid() else (-1, -1)
        first, last = (bisect_left(rows, row), bisect_right(rows, row)) if row >= 0 else (0, 0)
        if forward:
            place = bisect_right(columns, column, first, last) % len(rows)
        else:
            place = (bisect_left(columns, column, first, last) - 1) % len(rows)
        self.search_bar.set_match_info(place + 1, len(rows))
        index = model.index(rows[place], columns[place])
        self.table_view.setCurrentIndex(index)
        self.table_view.scrollTo(index)

    def cleanup(self) -> None:
        super().cleanup()
        self._cancel_workbook_load()
        self._load_jobs.clear()
        self._disconnect_theme_signal()
        self._detach_frozen_views()
        if hasattr(self, "ql_preview"):
            self.ql_preview.cleanup()
        # Close the row iterator before closing the workbook it reads from.
        self._set_model(None)
        close_reader(self._reader)
        self._reader = None
        self._formula_cache = {}

    def text_parts(self) -> Iterator[str]:
        """The shown rows as tab-separated values; text formats are copied as they are."""
        model = self._sheet()
        if model is None or isinstance(model, CsvTableModel):
            return
        for _row, cells in model.walk_shown([range(model.rowCount())], lambda: None):
            yield "\t".join(cells)

    def summary_lines(self) -> list[str]:
        return [self.status_label.text()]

    def retranslate_ui(self) -> None:
        if hasattr(self, "toggle_formulas_btn"):
            self.toggle_formulas_btn.setText(tr("Formulas"))
            self.toggle_formulas_btn.setToolTip(tr("Toggle Between Evaluated Values and Formulas"))
        if hasattr(self, "freeze_row_btn"):
            self.freeze_row_btn.setText(tr("Freeze Row 1"))
            self.freeze_row_btn.setToolTip(tr("Freeze First Row While Scrolling"))
        if hasattr(self, "freeze_col_btn"):
            self.freeze_col_btn.setText(tr("Freeze Col A"))
            self.freeze_col_btn.setToolTip(tr("Freeze First Column While Scrolling"))
        if hasattr(self, "sort_asc_btn"):
            self.sort_asc_btn.setText(tr("Sort A→Z"))
            self.sort_asc_btn.setToolTip(tr("Sort Active Column Ascending"))
        if hasattr(self, "sort_desc_btn"):
            self.sort_desc_btn.setText(tr("Sort Z→A"))
            self.sort_desc_btn.setToolTip(tr("Sort Active Column Descending"))
        if hasattr(self, "filter_edit"):
            self.filter_edit.setPlaceholderText(tr("Filter rows…"))
        if hasattr(self, "formula_edit"):
            self.formula_edit.setPlaceholderText(tr("Cell formula or value"))
        if hasattr(self, "export_btn"):
            self.export_btn.setText(tr("Export"))
            self.export_btn.setToolTip(tr("Export Active Sheet as CSV, JSON, or Markdown"))
        if hasattr(self, "action_export_csv"):
            self.action_export_csv.setText(tr("Export as CSV…"))
        if hasattr(self, "action_export_json"):
            self.action_export_json.setText(tr("Export as JSON…"))
        if hasattr(self, "action_export_md"):
            self.action_export_md.setText(tr("Export as Markdown…"))
        self.column_filters_btn.setText(tr("Column Filters"))
        self.column_filter_bar.retranslate_ui()
        self.job_bar.retranslate_ui()
        self.search_bar.retranslate_ui()
        self._update_status()
