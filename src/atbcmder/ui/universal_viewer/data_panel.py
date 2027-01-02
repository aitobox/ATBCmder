"""DataPanel — Asynchronous, lazy-loading structured data viewer for JSON, JSONL/NDJSON,
TOML, YAML (single & multi-document), XML, and Plist files.

Lists of objects can also be shown as a table. JSONL files of any size open as a table whose
records are read from the file when they are scrolled into view.
"""
from __future__ import annotations

import io
import logging
import os
import stat
import sys
import warnings
from array import array
from typing import Any, BinaryIO, Callable, Iterator, Optional, Sequence

from PySide6.QtCore import QEvent, QThread, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence, QPalette, QShortcut, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.utils import fast_json
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.utils.qt_utils import retire_cancelled_thread
from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .code_viewer import CodeViewerWidget
from .binary_data import BINARY_DATA_EXTENSIONS
from .data_parser import (
    describe_error,
    format_jsonpath,
    format_raw_source,
    format_xpath,
    get_type_kind,
    get_type_label,
    locate_error,
    minify_json,
    parse_data_bytes,
    parse_xml_bytes,
    serialize_subtree,
)
from .data_query import Hit, QueryError, is_query, parse_query
from .data_records import SAMPLE_RECORDS, LineRecords, ListRecords, index_lines, is_table, record_columns
from .data_table import DataTable
from .highlighter_pygments import PygmentsHighlighter
from .optional_package import MissingPackageError
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ERROR_STYLE
from .viewer_palette import viewer_palette

_log = logging.getLogger(__name__)

MAX_STRUCTURE_DEPTH = 50
MAX_TREE_NODES = 10_000
MAX_PREVIEW_ITEMS = 1000
ASYNC_PARSE_THRESHOLD = 64 * 1024  # 64 KiB: parse off GUI thread
#: Larger JSONL files are read through an index of their lines.
INDEX_THRESHOLD = 5 * 1024 * 1024
JSONL_EXTENSIONS = frozenset({".jsonl", ".ndjson"})
#: Most results of a filter expression that are shown.
MAX_HITS = 100_000
#: One very long line is slow to lay out.
MAX_MINIFIED_CHARS = 500_000
_TREE, _RAW, _TABLE, _NOTHING = range(4)  # pages of the view stack
LAZY_EXPAND_DEPTH = 2  # Eagerly populate depths 0..1; lazy-load depth >= 2 on expand

_SEGMENTS_ROLE = int(Qt.ItemDataRole.UserRole) + 1
_TYPE_KIND_ROLE = _SEGMENTS_ROLE + 1
_SCALAR_VALUE_ROLE = _SEGMENTS_ROLE + 2
_LAZY_DATA_ROLE = _SEGMENTS_ROLE + 3
_LAZY_SENTINEL_ROLE = _SEGMENTS_ROLE + 4
_TRUNCATION_ITEM_ROLE = _SEGMENTS_ROLE + 5


class _SpecialFileError(OSError):
    """Raised when a path resolves to a non-regular file."""


def _open_regular_binary(filepath: str) -> BinaryIO:
    """Open *filepath* for binary reading while guarding against blocking on special files."""
    if open is not io.open:
        return open(filepath, "rb")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(filepath, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _SpecialFileError(filepath)
        if hasattr(os, "set_blocking"):
            os.set_blocking(fd, True)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


class DataParseWorker(QThread):
    """Background worker that reads and parses a structured data file off the GUI thread."""

    parsed = Signal(int, object, str, bool)  # (generation, data, fmt_key, parser_truncated)
    failed = Signal(int, str, object)  # (generation, error_message, (line, column) or None)

    def __init__(
        self,
        generation: int,
        filepath: str,
        ext: str,
        *,
        max_structure_depth: int,
        max_xml_nodes: int,
        json_loads: Any = fast_json.loads,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._generation = generation
        self._filepath = filepath
        self._ext = ext
        self._max_structure_depth = max_structure_depth
        self._max_xml_nodes = max_xml_nodes
        self._json_loads = json_loads
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _is_cancelled(self) -> bool:
        return self._cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_cancelled():
            return
        try:
            with _open_regular_binary(self._filepath) as fh:
                raw = fh.read()
            if self._is_cancelled():
                return
            data, fmt_key, xml_trunc = parse_data_bytes(
                raw,
                self._ext,
                max_structure_depth=self._max_structure_depth,
                max_xml_nodes=self._max_xml_nodes,
                json_loads=self._json_loads,
            )
            if not self._is_cancelled():
                self.parsed.emit(self._generation, data, fmt_key, xml_trunc)
        except _SpecialFileError:
            if not self._is_cancelled():
                self.failed.emit(
                    self._generation,
                    safe_tr("Skipped special file '%s': not a regular file", self._filepath),
                    None,
                )
        except MissingPackageError as exc:
            if not self._is_cancelled():
                self.failed.emit(self._generation, str(exc), None)
        except ImportError:
            if not self._is_cancelled():
                self.failed.emit(self._generation, tr("YAML support requires 'pyyaml' library."), None)
        except Exception as exc:
            if not self._is_cancelled():
                self.failed.emit(
                    self._generation,
                    safe_tr("Could not parse file (%s): %s", self._ext, describe_error(exc)),
                    locate_error(exc),
                )


class DataPanel(BaseViewerPanel):
    """Panel providing tree & formatted source inspection for JSON, JSONL/NDJSON,
    TOML, YAML, XML, and Plist files.
    """

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.DATA]
    MAX_TREE_NODES: int = MAX_TREE_NODES
    MAX_PREVIEW_ITEMS: int = MAX_PREVIEW_ITEMS
    ASYNC_PARSE_THRESHOLD: int = ASYNC_PARSE_THRESHOLD
    LAZY_EXPAND_DEPTH: int = LAZY_EXPAND_DEPTH

    SUPPORTED_EXTENSIONS = frozenset({
        ".json", ".jsonl", ".ndjson", ".toml", ".yaml", ".yml", ".xml", ".plist",
        *BINARY_DATA_EXTENSIONS,
    })

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF
    REUSABLE = True

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DataPanel")

        self.filepath: str = ""
        self._data_format: str = "json"
        self._all_items: list[QTreeWidgetItem] = []
        self._total_nodes: int = 0
        self._truncated: bool = False
        self._is_raw_view: bool = False
        self._raw_loaded: bool = False
        self._last_filter_match_count: int = 0
        self._load_generation: int = 0
        self._parse_worker: Optional[DataParseWorker] = None
        self.async_parse_threshold: int = self.ASYNC_PARSE_THRESHOLD
        self.lazy_expand_depth: int = self.LAZY_EXPAND_DEPTH
        self._updating_theme: bool = False
        self._muted_fg: Optional[QColor] = None
        self._data: Any = None
        self._records: Optional[LineRecords] = None  # of a file read through an index
        self._columns: list[str] = []  # of that file
        self._table_path: Optional[tuple[str | int, ...]] = None  # of the list in the table
        self._table_has_hits = False  # the table shows values that an expression returned
        self._tree_is_partial = False  # the tree shows results or one record
        self._error_position: Optional[tuple[int, int]] = None
        self._parse_job = PanelJobSlot(self)
        self._filter_job = PanelJobSlot(self)
        self._raw_job = PanelJobSlot(self)
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()

    @property
    def is_loading(self) -> bool:
        return self._parse_worker is not None or (self._parse_job.is_running and self._records is None)

    @property
    def is_busy(self) -> bool:
        """True while loading, indexing, filtering, sorting or formatting goes on."""
        return (self.is_loading or self._parse_job.is_running or self._filter_job.is_running
                or self._raw_job.is_running or self.table.is_busy)

    @property
    def is_table_view(self) -> bool:
        return self.view_stack.currentIndex() == _TABLE

    @property
    def is_raw_view(self) -> bool:
        """Return True when showing formatted raw source instead of tree view."""
        return self._is_raw_view

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _type_color(self, type_kind: str, dark: bool) -> Optional[QColor]:
        if dark:
            colors = {
                "string": QColor("#7ee787"),
                "number": QColor("#79c0ff"),
                "bool": QColor("#d2a8ff"),
                "null": QColor("#ff7b72"),
            }
        else:
            colors = {
                "string": QColor("#116329"),
                "number": QColor("#0550ae"),
                "bool": QColor("#8250df"),
                "null": QColor("#cf222e"),
            }
        return colors.get(type_kind)

    def _muted_color(self) -> QColor:
        if self._muted_fg is None:
            self._muted_fg = QColor(viewer_palette().secondary_fg)
        return self._muted_fg

    def _apply_item_type_color(self, item: QTreeWidgetItem, type_kind: str, dark: bool) -> None:
        val_color = self._type_color(type_kind, dark)
        if val_color is not None:
            item.setForeground(1, val_color)
        item.setForeground(2, self._muted_color())

    def _apply_theme(self) -> None:
        """Apply theme-aware colors to banners, toolbar, tree items, and raw source viewer."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            pal = viewer_palette()
            err_bg, err_border, err_fg = pal.err_bg, pal.err_border, pal.err_fg
            warn_bg, warn_border, warn_fg = pal.warn_bg, pal.warn_border, pal.warn_fg
            bar_bg, bar_border = pal.header_bg, pal.header_border
            summary_fg = pal.secondary_fg
            muted_fg = QColor(pal.secondary_fg)
            self._muted_fg = muted_fg

            self.error_banner.setStyleSheet(
                f"QFrame#DataErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.truncation_banner.setStyleSheet(
                f"QFrame#DataTruncationBanner {{ background-color: {warn_bg}; border-bottom: 1px solid {warn_border}; }}"
            )
            self.truncation_label.setStyleSheet(
                f"color: {warn_fg}; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;"
            )
            self.top_bar.setStyleSheet(
                f"QFrame#DataTopBar {{ background-color: {bar_bg}; border-bottom: 1px solid {bar_border}; }}"
            )
            self.summary_label.setStyleSheet(
                f"color: {summary_fg}; font-size: {font_px('footnote')}px; margin-left: 8px; background: transparent;"
            )
            self.filter_count_label.setStyleSheet(
                f"color: {summary_fg}; font-size: {font_px('footnote')}px; padding: 0 4px; background: transparent;"
            )
            self.raw_highlighter.set_theme(dark)

            # Update existing tree item colors for theme switch
            for item in self._all_items:
                if item.data(0, _TRUNCATION_ITEM_ROLE):
                    item.setForeground(0, muted_fg)
                    continue
                kind = str(item.data(0, _TYPE_KIND_ROLE) or "")
                if kind:
                    self._apply_item_type_color(item, kind, dark)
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

    def closeEvent(self, event: Any) -> None:
        self.cleanup()
        super().closeEvent(event)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("DataErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        eb_layout.addWidget(self.error_label, 1)
        self.btn_error_line = QPushButton(self.error_banner)
        self.btn_error_line.hide()
        eb_layout.addWidget(self.btn_error_line)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 1b. Explicit Truncation Indicator Banner
        self.truncation_banner = QFrame(self)
        self.truncation_banner.setObjectName("DataTruncationBanner")
        tb_warn_layout = QHBoxLayout(self.truncation_banner)
        tb_warn_layout.setContentsMargins(*insets("lg", "xs"))
        self.truncation_label = QLabel(
            tr("Structure truncated for performance — switch to Raw Source to inspect full file."),
            self.truncation_banner,
        )
        tb_warn_layout.addWidget(self.truncation_label)
        self.truncation_banner.hide()
        layout.addWidget(self.truncation_banner)

        # 2. Top Toolbar
        self.top_bar = QFrame(self)
        self.top_bar.setObjectName("DataTopBar")
        tb_layout = QHBoxLayout(self.top_bar)
        tb_layout.setContentsMargins(*insets("md", "xs"))
        tb_layout.setSpacing(space("sm"))

        self.filter_edit = QLineEdit(self.top_bar)
        filter_holder = (
            tr("Filter keys & values (⌘F)...")
            if sys.platform == "darwin"
            else tr("Filter keys & values (Ctrl+F)...")
        )
        self.filter_edit.setPlaceholderText(filter_holder)
        self.filter_edit.setClearButtonEnabled(True)
        tb_layout.addWidget(self.filter_edit, 1)

        self.filter_count_label = QLabel("", self.top_bar)
        self.filter_count_label.setObjectName("DataFilterCountLabel")
        self.filter_count_label.hide()
        tb_layout.addWidget(self.filter_count_label)

        self.btn_expand_all = QPushButton(tr("Expand All"), self.top_bar)
        tb_layout.addWidget(self.btn_expand_all)

        self.btn_collapse_all = QPushButton(tr("Collapse All"), self.top_bar)
        tb_layout.addWidget(self.btn_collapse_all)

        self.btn_table = QPushButton(tr("Table"), self.top_bar)
        self.btn_table.setCheckable(True)
        self.btn_table.setEnabled(False)
        tb_layout.addWidget(self.btn_table)

        self.btn_minify = QPushButton(tr("Minify"), self.top_bar)
        self.btn_minify.setCheckable(True)
        self.btn_minify.hide()
        tb_layout.addWidget(self.btn_minify)

        self.btn_toggle_view = QPushButton(tr("Raw Source"), self.top_bar)
        self.btn_toggle_view.setCheckable(True)
        self.btn_toggle_view.setToolTip(tr("Toggle between structured Tree View and formatted Raw Source"))
        tb_layout.addWidget(self.btn_toggle_view)

        self.summary_label = QLabel("", self.top_bar)
        tb_layout.addWidget(self.summary_label)
        self._toolbar_overflow = OverflowController(self.top_bar)

        layout.addWidget(self.top_bar)

        # 3. View Stack: tree, raw source, table, and a note when nothing matches
        self.view_stack = QStackedWidget(self)
        layout.addWidget(self.view_stack, 1)

        # 3a. Main Tree Widget
        self.tree = QTreeWidget(self.view_stack)
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        self.tree.setAlternatingRowColors(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(0, 240)
        self.tree.setColumnWidth(1, 380)

        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.tree.setFont(mono_font)
        self.view_stack.addWidget(self.tree)

        # 3b. Formatted Raw Source Viewer
        self.raw_viewer = CodeViewerWidget(self.view_stack)
        self.raw_viewer.setReadOnly(True)
        self.raw_viewer.setUndoRedoEnabled(False)
        self.raw_highlighter = PygmentsHighlighter(self.raw_viewer.document())
        self.view_stack.addWidget(self.raw_viewer)

        # 3c. Table of a list of objects
        self.table = DataTable(self.view_stack)
        self.table.set_table_font(mono_font)
        self.view_stack.addWidget(self.table)

        # 3d. Nothing matches the filter
        self.nothing_label = QLabel(tr("No matches"), self.view_stack)
        self.nothing_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view_stack.addWidget(self.nothing_label)

        self._apply_theme()

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.btn_expand_all.clicked.connect(self._expand_all_nodes)
        self.btn_collapse_all.clicked.connect(self._collapse_to_root)
        self.btn_toggle_view.clicked.connect(self._on_toggle_view_clicked)
        self.btn_table.clicked.connect(self.toggle_table_view)
        self.btn_minify.clicked.connect(lambda _checked: self._load_raw_source())
        self.btn_error_line.clicked.connect(self.go_to_error)
        self.table.record_opened.connect(self._show_record)
        self.table.busy_changed.connect(lambda _busy: self._update_summary_label())
        self.tree.currentItemChanged.connect(lambda *_: self._update_view_buttons())
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)

        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    def _retire_parse_worker(self) -> None:
        worker = self._parse_worker
        if worker is None:
            return
        self._parse_worker = None
        try:
            worker.blockSignals(True)
        except RuntimeError:
            return
        for sig_name in ("parsed", "failed"):
            sig = getattr(worker, sig_name, None)
            if sig is not None:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        sig.disconnect()
                    except (RuntimeError, TypeError):
                        pass
        worker.cancel()
        try:
            worker.requestInterruption()
        except RuntimeError:
            pass
        try:
            worker.setParent(None)
        except RuntimeError:
            pass
        try:
            if worker.isRunning():
                worker.blockSignals(False)
        except RuntimeError:
            pass
        retire_cancelled_thread(worker, 200)

    def show_search_bar(self) -> None:
        if self._is_raw_view:
            self.toggle_raw_view(False)
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def zoom_in(self) -> None:
        if self._is_raw_view:
            self.raw_viewer.zoom_in()
            return
        self._set_data_font(min(32, self.tree.font().pointSize() + 1))

    def _set_data_font(self, points: int) -> None:
        font = self.tree.font()
        font.setPointSize(points)
        self.tree.setFont(font)
        self.table.set_table_font(font)

    def zoom_out(self) -> None:
        if self._is_raw_view:
            self.raw_viewer.zoom_out()
            return
        self._set_data_font(max(8, self.tree.font().pointSize() - 1))

    def reset_zoom(self) -> None:
        if self._is_raw_view:
            self.raw_viewer.zoom_reset()
            return
        self._set_data_font(11)

    def toggle_raw_view(self, show_raw: Optional[bool] = None) -> None:
        """Switch between structured Tree View and syntax-highlighted Raw Source."""
        target = (not self._is_raw_view) if show_raw is None else bool(show_raw)
        if target and self._records is not None:  # too large; the Text view reads it in parts
            target = False
        was_raw, self._is_raw_view = self._is_raw_view, target
        if target:
            self._ensure_raw_source_loaded()
            self.view_stack.setCurrentIndex(_RAW)
        elif was_raw:
            self.view_stack.setCurrentIndex(_TREE)
            if self.filter_edit.text().strip():
                self._apply_filter()
        self._update_view_buttons()

    def _on_toggle_view_clicked(self, checked: bool) -> None:
        self.toggle_raw_view(checked)

    def _update_view_buttons(self) -> None:
        """Sync the view buttons with the shown page and with what the data allows."""
        raw, table = self._is_raw_view, self.btn_table.isChecked() and not self._is_raw_view
        self.btn_toggle_view.setChecked(raw)
        self.btn_toggle_view.setText(tr("Tree View") if raw else tr("Raw Source"))
        self.btn_toggle_view.setEnabled(self._records is None)
        self.btn_table.setChecked(table)
        self.btn_table.setText(tr("Tree View") if table else tr("Table"))
        self.btn_table.setEnabled(not raw and (table or self._find_table() is not None))
        for button in (self.btn_expand_all, self.btn_collapse_all):
            button.setEnabled(not raw and not table)
        self._update_truncation_banner()
        self.btn_minify.setVisible(raw and self._data_format in ("json", "jsonl") and self._error_position is None)

    def _ensure_raw_source_loaded(self) -> None:
        if not self._raw_loaded and self.filepath:
            self._raw_loaded = True
            self._load_raw_source()

    def _load_raw_source(self, then: Optional[Callable[[], None]] = None) -> None:
        """Format the file, off the GUI thread unless it is small, and show its text."""
        path, minify = self.filepath, self.btn_minify.isChecked()
        ext = os.path.splitext(path)[1].lower()

        def work() -> tuple[str, str]:
            with _open_regular_binary(path) as fh:
                raw = fh.read()
            if minify:
                text = minify_json(raw.decode("utf-8-sig", "replace"))
                if len(text) <= MAX_MINIFIED_CHARS:
                    return text, "json"
            return format_raw_source(raw, ext)

        def show(result: tuple[str, str]) -> None:
            text, language = result
            self.raw_highlighter.set_theme(self._is_dark_theme())
            self.raw_highlighter.set_language(language)
            self.raw_viewer.toggle_word_wrap(minify)
            self.raw_viewer.setPlainText(text)
            if then is not None:
                then()

        def fail(error: Exception) -> None:
            self.raw_viewer.setPlainText(safe_tr("Could not load raw source: %s", str(error)))

        self._raw_job.cancel()
        try:
            if os.path.getsize(path) >= self.async_parse_threshold:
                self.raw_viewer.setPlainText(tr("Loading…"))
                self._raw_job.start(lambda _ctx: work(), on_done=show, on_error=fail)
            else:
                show(work())
        except Exception as exc:  # anything a malformed file makes a formatter raise
            fail(exc)

    def go_to_error(self) -> None:
        """Show the source with the cursor where parsing failed."""
        if self._error_position is None:
            return
        line, column = self._error_position

        def mark() -> None:
            viewer = self.raw_viewer
            viewer.goto_line(min(line, viewer.document().blockCount()))
            cursor = viewer.textCursor()
            offset = min(max(0, column - 1), cursor.block().length() - 1)
            cursor.setPosition(cursor.block().position() + offset)
            viewer.setTextCursor(cursor)
            row = QTextEdit.ExtraSelection()
            row.format.setBackground(QColor(viewer_palette().err_bg))
            row.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            row.cursor = QTextCursor(cursor)
            spot = QTextEdit.ExtraSelection()
            spot.format.setBackground(QColor(viewer_palette().err_border))
            spot.cursor = QTextCursor(cursor)
            spot.cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
            viewer.setExtraSelections([row, spot])
            viewer.setFocus()

        self._raw_loaded = True
        self.toggle_raw_view(True)
        self._load_raw_source(mark)

    # ------------------------------------------------------------------
    # Table of a list of objects
    # ------------------------------------------------------------------

    def _value_at(self, segments: Sequence[str | int]) -> Any:
        """Value in the document at *segments*; raises :class:`LookupError`."""
        value = self._data
        for segment in segments:
            if isinstance(value, dict) and segment not in value:  # YAML allows keys that are not text
                value = next(item for key, item in value.items() if str(key) == segment)
            elif isinstance(value, (dict, list)):
                value = value[segment]
            else:
                raise LookupError(segment)
        return value

    def _find_table(self) -> Optional[tuple[tuple[str | int, ...], list[Any]]]:
        """The list of objects that the selection is in, or else the first one near the root."""
        if self._records is not None:
            return (), []
        item: Optional[QTreeWidgetItem] = self.tree.currentItem()
        paths = []
        while item is not None:
            paths.append(self._item_segments(item))
            item = item.parent()
        paths.append(())
        if isinstance(self._data, dict):
            paths.extend((str(key),) for key in self._data)
        for path in paths:
            try:
                value = self._value_at(path)
            except (LookupError, StopIteration, TypeError):
                continue
            if is_table(value):
                return path, value
        return None

    def toggle_table_view(self, show_table: Optional[bool] = None) -> None:
        """Switch between the tree and a table of the list of objects that is selected."""
        target = (not self.is_table_view) if show_table is None else bool(show_table)
        found = self._find_table() if target else None
        if target and found is None:
            self._update_view_buttons()
            return
        self._is_raw_view = False
        self.btn_table.setChecked(target)
        if found is not None:
            path, records = found
            if self._records is None and (path != self._table_path or self._table_has_hits):
                self.table.set_records(ListRecords(records), record_columns(iter(records)))
                self._table_path, self._table_has_hits = path, False
            self.view_stack.setCurrentIndex(_TABLE)
        elif self._records is not None:
            self._show_record(max(0, self.table.currentIndex().row()))
            return
        else:
            self._restore_tree()
            self.view_stack.setCurrentIndex(_TREE)
        self._update_view_buttons()
        self._apply_filter()
        self._update_summary_label()

    def _show_record(self, number: int) -> None:
        """Show one record of the table as a tree."""
        if number >= len(self.table.records):
            return
        known, record = self.table.records.cached(number)
        if not known:
            return
        base = self._table_path or ()
        self._fill_tree(self._child_nodes([(number, record)], (base if not self._table_has_hits else ())))
        self._tree_is_partial = True
        self.btn_table.setChecked(False)
        self.view_stack.setCurrentIndex(_TREE)
        self.tree.setFocus()
        self._update_view_buttons()

    def _open_indexed(self, filepath: str) -> None:
        """Show a JSONL file as a table while its lines are still being counted."""
        self._data_format = "jsonl"
        self.summary_label.setText(tr("Loading…"))

        def work(ctx: JobContext) -> int:
            first = True

            def publish(starts: array) -> None:
                nonlocal first
                sample: tuple[list[str], dict[int, list[Any]]] = ([], {})
                if first:
                    first = False
                    head = LineRecords(lambda: _open_regular_binary(filepath))
                    head.extend(starts)
                    blocks = head.load(range(min(len(starts), SAMPLE_RECORDS)), ctx.check)
                    sample = record_columns(iter([record for block in blocks.values() for record in block])), blocks
                ctx.publish((starts, *sample))

            with _open_regular_binary(filepath) as stream:
                return index_lines(stream, ctx.check, publish)[-1]

        def show(part: tuple[array, list[str], dict[int, list[Any]]]) -> None:
            starts, columns, blocks = part
            if self._records is None:
                self._records = LineRecords(lambda: _open_regular_binary(filepath))
                self._records.extend(starts)
                self._records.store(blocks)
                self._columns = columns
                self.table.set_records(self._records, columns)
                self._table_path = ()
                self.btn_table.setChecked(True)
                self.view_stack.setCurrentIndex(_TABLE)
                self._update_view_buttons()
            else:
                self._records.extend(starts)
                self.table.records_added()
            self._update_summary_label()

        def finish(end: int) -> None:
            if self._records is None:
                self._show_error(tr("File is empty or missing."))
                return
            self._records.finish(end)
            self._apply_filter()
            self._update_summary_label()

        def fail(error: Exception) -> None:
            self._show_error(safe_tr("Could not parse file (%s): %s", ".jsonl", str(error)))

        self._parse_job.start(work, on_done=finish, on_partial=show, on_error=fail)

    def _collapse_to_root(self) -> None:
        self.tree.collapseAll()
        self.tree.expandToDepth(0)

    def _expand_all_nodes(self) -> None:
        self._materialize_all_lazy_nodes()
        self.tree.expandAll()

    # ------------------------------------------------------------------
    # JSONPath, XPath, and Subtree Copy Helpers
    # ------------------------------------------------------------------

    def _item_segments(self, item: QTreeWidgetItem) -> tuple[str | int, ...]:
        segs = item.data(0, _SEGMENTS_ROLE)
        if isinstance(segs, tuple):
            return segs
        if isinstance(segs, list):
            return tuple(segs)
        return ()

    def get_item_jsonpath(self, item: QTreeWidgetItem) -> str:
        """Return a valid JSONPath expression (e.g. ``$['a.b'][0].name``) for *item*."""
        return format_jsonpath(self._item_segments(item))

    def get_item_xpath(self, item: QTreeWidgetItem) -> str:
        """Return a valid XPath expression (e.g. ``/root/item[1]/@id``) for *item*."""
        return format_xpath(self._item_segments(item))

    def _reconstruct_item_value(self, item: QTreeWidgetItem) -> Any:
        """Reconstruct a Python data subtree from *item* (including unexpanded lazy data)."""
        lazy_payload = item.data(0, _LAZY_DATA_ROLE)
        if lazy_payload is not None:
            return lazy_payload[0]

        kind = str(item.data(0, _TYPE_KIND_ROLE) or "")
        if kind == "object":
            result: dict[str, Any] = {}
            for i in range(item.childCount()):
                child = item.child(i)
                if child.data(0, _LAZY_SENTINEL_ROLE) or child.data(0, _TRUNCATION_ITEM_ROLE):
                    continue
                result[child.text(0)] = self._reconstruct_item_value(child)
            return result
        if kind == "array":
            arr: list[Any] = []
            for i in range(item.childCount()):
                child = item.child(i)
                if child.data(0, _LAZY_SENTINEL_ROLE) or child.data(0, _TRUNCATION_ITEM_ROLE):
                    continue
                arr.append(self._reconstruct_item_value(child))
            return arr

        scalar = item.data(0, _SCALAR_VALUE_ROLE)
        if kind == "null":
            return None
        if scalar is not None:
            return scalar
        return item.text(1)

    def get_item_subtree_text(self, item: QTreeWidgetItem) -> str:
        """Return serialized subtree text for *item*."""
        return serialize_subtree(self._item_value(item), self._data_format)

    def _item_value(self, item: QTreeWidgetItem) -> Any:
        """The whole value of *item*, including children that the tree leaves out."""
        if self._records is None and self._data is not None:
            try:
                return self._value_at(self._item_segments(item))
            except (LookupError, StopIteration, TypeError):
                _log.debug("No value at %s", self._item_segments(item))
        return self._reconstruct_item_value(item)

    def _show_context_menu(self, pos: Any) -> None:
        item = self.tree.itemAt(pos)
        if not item:
            return

        menu = QMenu(self)
        action_copy_val = QAction(tr("Copy Value"), menu)
        action_copy_val.triggered.connect(lambda: self._copy_to_clipboard(item.text(1)))
        menu.addAction(action_copy_val)

        action_copy_key = QAction(tr("Copy Key"), menu)
        action_copy_key.triggered.connect(lambda: self._copy_to_clipboard(item.text(0)))
        menu.addAction(action_copy_key)

        if self._data_format == "xml":
            xpath = self.get_item_xpath(item)
            action_copy_xpath = QAction(safe_tr("Copy XPath (%s)", xpath), menu)
            action_copy_xpath.triggered.connect(lambda: self._copy_to_clipboard(xpath))
            menu.addAction(action_copy_xpath)
        else:
            jsonpath = self.get_item_jsonpath(item)
            action_copy_jp = QAction(safe_tr("Copy JSONPath (%s)", jsonpath), menu)
            action_copy_jp.triggered.connect(lambda: self._copy_to_clipboard(jsonpath))
            menu.addAction(action_copy_jp)

        action_copy_subtree = QAction(tr("Copy Subtree"), menu)
        action_copy_subtree.triggered.connect(
            lambda: self._copy_to_clipboard(self.get_item_subtree_text(item))
        )
        menu.addAction(action_copy_subtree)
        for title, fmt in ((tr("Copy as JSON"), "json"), (tr("Copy as YAML"), "yaml")):
            action = QAction(title, menu)
            action.triggered.connect(
                lambda _checked=False, f=fmt: self._copy_to_clipboard(serialize_subtree(self._item_value(item), f)))
            menu.addAction(action)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)

    def _show_error(self, message: str, position: Optional[tuple[int, int]] = None) -> None:
        self.error_label.setText(message)
        self._error_position = position
        self.btn_error_line.setVisible(position is not None)
        if position is not None:
            self.btn_error_line.setText(f"{tr('Go to Line')} {position[0]}:{position[1]}")
        self.error_banner.show()

    def _update_truncation_banner(self) -> None:
        self.truncation_banner.setVisible(self._truncated and not self.btn_table.isChecked() and not self._is_raw_view)

    # ------------------------------------------------------------------
    # Loading (sync for tiny files, background DataParseWorker for larger files)
    # ------------------------------------------------------------------

    def load(self, filepath: str, *, async_load: Optional[bool] = None) -> None:
        self._connect_theme_signal()
        self._load_generation += 1
        current_gen = self._load_generation
        self._retire_parse_worker()
        self._reset_data()

        self.filepath = filepath
        self._is_loaded = True
        self._raw_loaded = False
        self.raw_viewer.clear()
        self.error_banner.hide()
        self.truncation_banner.hide()
        self.filter_count_label.hide()
        self.filter_count_label.setText("")
        self._last_filter_match_count = 0
        self.tree.clear()
        self._all_items.clear()
        self._total_nodes = 0
        self._truncated = False
        self.summary_label.setText("")

        try:
            st = os.stat(filepath)
        except OSError:
            self._show_error(tr("File is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._show_error(tr("File is empty or missing."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        if ext in JSONL_EXTENSIONS and st.st_size > INDEX_THRESHOLD:
            self._open_indexed(filepath)
            return
        if st.st_size > self.MAX_RENDER_SIZE:
            self._show_error(
                safe_tr(
                    "Could not parse file (%s): %s",
                    ext or os.path.basename(filepath),
                    f"File size ({st.st_size} bytes) exceeds render limit ({self.MAX_RENDER_SIZE} bytes)",
                )
            )
            return

        use_async = (
            async_load if async_load is not None else (st.st_size >= self.async_parse_threshold)
        )
        max_xml_nodes = max(100, self.MAX_TREE_NODES * 2)

        if use_async:
            self.summary_label.setText(tr("Loading…"))
            worker = DataParseWorker(
                generation=current_gen,
                filepath=filepath,
                ext=ext,
                max_structure_depth=MAX_STRUCTURE_DEPTH,
                max_xml_nodes=max_xml_nodes,
                json_loads=fast_json.loads,
                parent=self,
            )
            self._parse_worker = worker
            worker.parsed.connect(self._on_worker_parsed)
            worker.failed.connect(self._on_worker_failed)
            worker.start()
            return

        # Small file: parse synchronously so instant loads complete without thread latency
        try:
            with _open_regular_binary(filepath) as fh:
                raw = fh.read()
            data, fmt_key, parser_truncated = parse_data_bytes(
                raw,
                ext,
                max_structure_depth=MAX_STRUCTURE_DEPTH,
                max_xml_nodes=max_xml_nodes,
                json_loads=fast_json.loads,
            )
            self._populate_tree(data, fmt_key, parser_truncated)
        except _SpecialFileError:
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
        except MissingPackageError as exc:
            self._show_error(str(exc))
        except ImportError:
            self._show_error(tr("YAML support requires 'pyyaml' library."))
        except Exception as exc:
            _log.warning("Failed to parse data file %s: %s", filepath, exc)
            self._show_error(safe_tr("Could not parse file (%s): %s", ext, describe_error(exc)), locate_error(exc))

    def _reset_data(self) -> None:
        """Forget the document and return to an empty tree."""
        for job in (self._parse_job, self._filter_job, self._raw_job):
            job.cancel()
        self._data = self._records = self._table_path = self._error_position = None
        self._table_has_hits = self._tree_is_partial = False
        self.table.set_records(ListRecords([]), [])
        self.btn_table.setChecked(False)
        self.btn_minify.setChecked(False)
        self.raw_viewer.setExtraSelections([])
        self._show_query_error(None)
        self.view_stack.setCurrentIndex(_RAW if self._is_raw_view else _TREE)
        self._update_view_buttons()

    def _on_worker_parsed(self, generation: int, data: Any, fmt_key: str, parser_truncated: bool) -> None:
        if generation != self._load_generation:
            return
        self._parse_worker = None
        ext = os.path.splitext(self.filepath)[1].lower() if self.filepath else ""
        try:
            self._populate_tree(data, fmt_key, parser_truncated)
        except Exception as exc:
            _log.warning("Failed to build data tree for %s: %s", self.filepath, exc)
            self._show_error(safe_tr("Could not parse file (%s): %s", ext, str(exc)))

    def _on_worker_failed(
        self, generation: int, error_message: str, position: Optional[tuple[int, int]] = None
    ) -> None:
        if generation != self._load_generation:
            return
        self._parse_worker = None
        self.summary_label.setText("")
        self._show_error(error_message, position)
        if self._is_raw_view:
            self._ensure_raw_source_loaded()
        self._update_view_buttons()

    def _populate_tree(self, data: Any, fmt_key: str, parser_truncated: bool) -> None:
        self._data = data
        self._data_format = fmt_key
        self._truncated = bool(parser_truncated)
        self._fill_tree(self._child_nodes(self._children_of(data), ()) if isinstance(data, (dict, list))
                        else [("", data, ())])
        if self._is_raw_view:
            self._ensure_raw_source_loaded()
        self._update_view_buttons()
        if self.filter_edit.text().strip():
            self._apply_filter()

    def _fill_tree(self, nodes: Any) -> None:
        """Replace the tree with *nodes*: title, value and path of each top-level item."""
        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            self.tree.clear()
            self._all_items.clear()
            self._add_nodes(self.tree.invisibleRootItem(), nodes, depth=0, total=0)
            self.tree.expandToDepth(0)
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)
        self._total_nodes = len(self._all_items)
        self._update_truncation_banner()
        self._update_summary_label()

    def _restore_tree(self) -> None:
        """Show the whole document again after results or a single record."""
        if self._tree_is_partial and self._records is None:
            self._tree_is_partial = False
            data = self._data
            self._fill_tree(self._child_nodes(self._children_of(data), ()) if isinstance(data, (dict, list))
                            else [("", data, ())])

    def _parse_xml(self, source: Any) -> dict[str, Any]:
        """Convert XML stream/bytes to a nested dictionary/list structure."""
        raw = source.read() if hasattr(source, "read") else bytes(source)
        parsed, xml_trunc = parse_xml_bytes(
            raw,
            max_structure_depth=MAX_STRUCTURE_DEPTH,
            max_xml_nodes=max(100, self.MAX_TREE_NODES * 2),
        )
        if xml_trunc:
            self._truncated = True
        return parsed

    def _add_truncation_item(self, parent_item: QTreeWidgetItem, remaining: int) -> None:
        trunc_item = QTreeWidgetItem(parent_item, [safe_tr("... (%d more items)", remaining), "", ""])
        trunc_item.setData(0, _TRUNCATION_ITEM_ROLE, True)
        trunc_item.setForeground(0, self._muted_color())
        self._all_items.append(trunc_item)

    def _attach_lazy_placeholder(
        self, item: QTreeWidgetItem, container: Any, next_depth: int, segments: tuple[str | int, ...]
    ) -> None:
        item.setData(0, _LAZY_DATA_ROLE, (container, next_depth, segments))
        sentinel = QTreeWidgetItem(item, [tr("Loading…"), "", ""])
        sentinel.setData(0, _LAZY_SENTINEL_ROLE, True)

    def _materialize_item(self, item: QTreeWidgetItem) -> bool:
        """Populate children of a lazily deferred container *item* on demand."""
        payload = item.data(0, _LAZY_DATA_ROLE)
        if payload is None:
            return False

        # Release reference immediately before recursing
        item.setData(0, _LAZY_DATA_ROLE, None)
        for idx in range(item.childCount() - 1, -1, -1):
            child = item.child(idx)
            if child.data(0, _LAZY_SENTINEL_ROLE):
                item.takeChild(idx)

        container, depth, segments = payload
        self._add_nodes(item, self._child_nodes(self._children_of(container), segments), depth, len(container))
        self._total_nodes = len(self._all_items)
        self._update_truncation_banner()
        self._update_summary_label()
        return True

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        """Populate children lazily when the user expands a deferred node."""
        if item.data(0, _LAZY_DATA_ROLE) is None:
            return
        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            self._materialize_item(item)
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)

    def _materialize_all_lazy_nodes(self) -> None:
        """Materialize all deferred nodes (bounded by MAX_TREE_NODES) for Expand All / Filter."""
        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            idx = 0
            while idx < len(self._all_items) and len(self._all_items) < self.MAX_TREE_NODES:
                item = self._all_items[idx]
                if item.data(0, _LAZY_DATA_ROLE) is not None:
                    self._materialize_item(item)
                idx += 1
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)

    @staticmethod
    def _children_of(container: Any) -> Iterator[tuple[str | int, Any]]:
        return iter(((str(key), value) for key, value in container.items()) if isinstance(container, dict)
                    else enumerate(container))

    @staticmethod
    def _child_nodes(
        children: Any, parent: tuple[str | int, ...]
    ) -> Iterator[tuple[str, Any, tuple[str | int, ...]]]:
        """Title, value and path of *children*, which are pairs of a key and a value."""
        for key, value in children:
            yield f"[{key}]" if isinstance(key, int) else key, value, (*parent, key)

    def _add_nodes(self, parent_item: QTreeWidgetItem, nodes: Any, depth: int, total: int) -> None:
        """Add *nodes* below *parent_item*. *total* is their number, or 0 when it is not known."""
        if depth > MAX_STRUCTURE_DEPTH:
            self._truncated = True
            return
        if len(self._all_items) >= self.MAX_TREE_NODES:
            return
        dark = self._is_dark_theme()
        for index, (title, value, segments) in enumerate(nodes):
            if index >= self.MAX_PREVIEW_ITEMS or len(self._all_items) >= self.MAX_TREE_NODES:
                self._add_truncation_item(parent_item, (total or self._top_level_count()) - index)
                self._truncated = True
                return
            container = isinstance(value, (dict, list))
            kind = get_type_kind(value)
            text = "" if container else "null" if value is None else str(value)
            item = QTreeWidgetItem(parent_item, [title, text, get_type_label(value)])
            item.setData(0, _SEGMENTS_ROLE, segments)
            item.setData(0, _TYPE_KIND_ROLE, kind)
            if not container:
                item.setData(0, _SCALAR_VALUE_ROLE, value)
            self._apply_item_type_color(item, kind, dark)
            self._all_items.append(item)
            if container and value:
                if depth + 1 >= self.lazy_expand_depth:
                    self._attach_lazy_placeholder(item, value, depth + 1, segments)
                else:
                    self._add_nodes(item, self._child_nodes(self._children_of(value), segments), depth + 1, len(value))

    def _top_level_count(self) -> int:
        if self._tree_is_partial:
            return self._last_filter_match_count
        return len(self._data) if isinstance(self._data, (dict, list)) else 1

    # ------------------------------------------------------------------
    # Filter: words to search for, or a JSONPath / jq expression
    # ------------------------------------------------------------------

    def _apply_filter(self) -> None:
        text = self.filter_edit.text().strip()
        self._filter_job.cancel()
        self._show_query_error(None)
        if self._is_raw_view:
            return
        if not text:
            self._clear_filter()
            return
        if is_query(text):
            try:
                self._run_query(text)
            except QueryError as error:
                self._show_query_error(error)
            return
        if not self.btn_table.isChecked():
            self._restore_tree()
            self._filter_tree(text.lower())
            return
        self._restore_table()
        records, needle = self.table.records, text.lower()

        def show(rows: array) -> None:
            self.table.set_filter(rows)
            self._show_match_count(len(rows))

        self._run_filter(lambda check: records.search(needle, check), show)

    def _clear_filter(self) -> None:
        self._last_filter_match_count = 0
        self.filter_count_label.setText("")
        self.filter_count_label.hide()
        if self.btn_table.isChecked():
            self._restore_table()
            self.table.set_filter(None)
            self.view_stack.setCurrentIndex(_TABLE)
            return
        self.view_stack.setCurrentIndex(_TREE)
        if self._records is None:
            self._restore_tree()
        for item in self._all_items:
            item.setHidden(False)

    def _restore_table(self) -> None:
        """Show the records again after an expression returned other values."""
        if not self._table_has_hits:
            return
        self._table_has_hits = False
        if self._records is not None:
            self.table.set_records(self._records, self._columns)
        elif self._table_path is not None:
            records = self._value_at(self._table_path)
            self.table.set_records(ListRecords(records), record_columns(iter(records)))

    def _run_filter(self, work: Callable[[Callable[[], None]], Any], show: Callable[[Any], None]) -> None:
        """Run *work* at once for small files and on a worker for others."""
        try:
            small = os.path.getsize(self.filepath) < self.async_parse_threshold
        except OSError:
            small = True
        if small:
            show(work(lambda: None))
            return
        self.filter_count_label.setText("…")
        self.filter_count_label.show()
        self._filter_job.start(lambda ctx: work(ctx.check), on_done=show, on_error=lambda _error: show([]))

    def _run_query(self, text: str) -> None:
        query = parse_query(text)
        in_table = self.btn_table.isChecked()
        if in_table or self._records is not None:
            if not in_table:  # one record is open; results belong in the table
                self.btn_table.setChecked(True)
                self._update_view_buttons()
            self._restore_table()
            records = self.table.records

            def find(check: Callable[[], None]) -> list[Hit]:
                picked = query.rows(len(records))
                rows = None if len(picked) == len(records) else picked
                hits: list[Hit] = []
                for path, value in query.run_records(records.walk(rows, check)):
                    hits.append((path, None if len(path) == 1 else value))  # records stay in the file
                    if len(hits) >= MAX_HITS * (10 if len(path) == 1 else 1):
                        break
                return hits

            self._run_filter(find, self._show_hits_in_table)
            return
        data = self._data

        def run(check: Callable[[], None]) -> list[Hit]:
            hits = []
            for hit in query.run(data):
                check()
                hits.append(hit)
                if len(hits) >= MAX_HITS:
                    break
            return hits

        def show(hits: list[Hit]) -> None:
            self._show_match_count(len(hits))
            self._tree_is_partial = True
            name = format_xpath if self._data_format == "xml" else format_jsonpath
            self._fill_tree((name(path), value, path) for path, value in hits)

        self._run_filter(run, show)

    def _show_hits_in_table(self, hits: list[Hit]) -> None:
        self._show_match_count(len(hits))
        if all(len(path) == 1 for path, _value in hits):
            self.table.set_filter(array("Q", (int(path[0]) for path, _value in hits)))
            return
        values = [value for _path, value in hits]
        self._table_has_hits = True
        self.table.set_records(ListRecords(values), record_columns(iter(values)))

    def _show_match_count(self, count: int) -> None:
        self._last_filter_match_count = count
        self.filter_count_label.setText(safe_tr("%d matches", count))
        self.filter_count_label.show()
        page = _TABLE if self.btn_table.isChecked() else _TREE
        self.view_stack.setCurrentIndex(page if count else _NOTHING)

    def _show_query_error(self, error: Optional[QueryError]) -> None:
        message = safe_tr("Syntax error at character %d", error.position) if error is not None else ""
        self.filter_edit.setStyleSheet(ERROR_STYLE if message else "")
        self.filter_edit.setToolTip(message or "$.items[*].name\n.items[] | select(.price < 10) | .name\n.price < 10")
        if message:
            self.filter_count_label.setText(message)
            self.filter_count_label.show()

    def _filter_tree(self, query: str) -> None:
        self._materialize_all_lazy_nodes()
        match_count = 0

        def check_item(item: QTreeWidgetItem) -> bool:
            nonlocal match_count
            if item.data(0, _LAZY_SENTINEL_ROLE):
                return False
            self_match = any(query in item.text(column).lower() for column in range(3))
            if self_match and not item.data(0, _TRUNCATION_ITEM_ROLE):
                match_count += 1
            child_matches = [check_item(item.child(i)) for i in range(item.childCount())]
            item.setHidden(not (self_match or any(child_matches)))
            if any(child_matches):
                item.setExpanded(True)
            return self_match or any(child_matches)

        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            root = self.tree.invisibleRootItem()
            for i in range(root.childCount()):
                check_item(root.child(i))
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)
        self._show_match_count(match_count)

    def _update_summary_label(self) -> None:
        if self._records is not None or self.btn_table.isChecked():
            busy = "…" if self._parse_job.is_running or self.table.is_busy else ""
            self.summary_label.setText(safe_tr("%d rows", len(self._records or self.table.records)) + busy)
            return
        if self._total_nodes > 0 or (self._is_loaded and not self.error_banner.isVisible()):
            self.summary_label.setText(safe_tr("%d items", self._total_nodes))
        else:
            self.summary_label.setText("")

    def cleanup(self) -> None:
        super().cleanup()
        self._load_generation += 1
        self._retire_parse_worker()
        self._is_raw_view = False
        self._reset_data()
        self._disconnect_theme_signal()
        self.filter_edit.clear()
        self.filter_count_label.setText("")
        self.filter_count_label.hide()
        self._last_filter_match_count = 0
        self.truncation_banner.hide()
        self.tree.clear()
        self.raw_viewer.clear()
        self._all_items.clear()
        self._total_nodes = 0
        self._truncated = False
        self._raw_loaded = False
        self.summary_label.setText("")

    def summary_lines(self) -> list[str]:
        return [self.summary_label.text()]

    def retranslate_ui(self) -> None:
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        filter_holder = (
            tr("Filter keys & values (⌘F)...")
            if sys.platform == "darwin"
            else tr("Filter keys & values (Ctrl+F)...")
        )
        self.filter_edit.setPlaceholderText(filter_holder)
        self.btn_expand_all.setText(tr("Expand All"))
        self.btn_collapse_all.setText(tr("Collapse All"))
        self.btn_minify.setText(tr("Minify"))
        self.nothing_label.setText(tr("No matches"))
        self._update_view_buttons()
        self.btn_toggle_view.setToolTip(
            tr("Toggle between structured Tree View and formatted Raw Source")
        )
        self.truncation_label.setText(
            tr("Structure truncated for performance — switch to Raw Source to inspect full file.")
        )
        if self.filter_edit.text().strip():
            self.filter_count_label.setText(safe_tr("%d matches", self._last_filter_match_count))
        if self._total_nodes > 0:
            self._update_summary_label()
