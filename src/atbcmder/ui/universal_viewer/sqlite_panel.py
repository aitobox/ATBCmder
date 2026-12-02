"""SqlitePanel — High-performance read-only SQLite explorer for .sqlite, .sqlite3, and .db files."""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import stat
import threading
import warnings
from typing import Any, Iterator, Optional, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .document_search import compile_query
from .search_bar import ViewerSearchBar
from .spreadsheet_panel import VirtualSpreadsheetModel
from .sqlite_export import (
    build_table_select_sql,
    export_to_csv,
    export_to_json,
    export_to_sql,
    stream_table_rows,
)
from .sqlite_inspector import (
    CellBlobInspectorDialog,
    SchemaExplorerWidget,
    load_table_schema,
)
from .sqlite_query_console import SqlQueryConsoleWidget
from .sqlite_readonly import open_read_only, quote_sqlite_identifier

_log = logging.getLogger(__name__)


def _format_cell_value(val: Any) -> str:
    """Format SQLite cell value safely for tabular display."""
    if val is None:
        return "NULL"
    if isinstance(val, (bytes, bytearray, memoryview)):
        return f"<BLOB: {len(val)} B>"
    return str(val)


ROW_COUNT_UNKNOWN = -1  # count failed (e.g. a broken view)
ROW_COUNT_PENDING = -2  # still being counted in the background

#: Debounce interval for full-table background LIKE search.
SEARCH_DEBOUNCE_MS = 180
#: Maximum matching rows materialized by a full-table background search.
MAX_TABLE_SEARCH_ROWS = 20_000


def _open_read_only(filepath: str) -> sqlite3.Connection:
    """Open *filepath* read-only (see sqlite_readonly for the guarantees)."""
    return open_read_only(filepath).connection


class SqliteTableModel(VirtualSpreadsheetModel):
    """Virtual table model keeping raw SQLite values alongside formatted strings for inspection."""

    def __init__(
        self,
        row_generator: Iterator[Sequence[str]],
        raw_rows: list[tuple[Any, ...]],
        batch_size: int = 500,
        headers: Optional[Sequence[str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        self._raw_rows = raw_rows
        super().__init__(row_generator, batch_size=batch_size, headers=headers, parent=parent)

    @property
    def headers(self) -> list[str]:
        return list(self._headers or [])

    def raw_value(self, row: int, col: int) -> Any:
        if 0 <= row < len(self._raw_rows):
            r = self._raw_rows[row]
            if 0 <= col < len(r):
                return r[col]
        return None

    def close(self) -> None:
        super().close()
        self._raw_rows.clear()


class _TableLoadSignals(QObject):
    loaded = Signal(int, object)  # (generation, _TableLoadResult)
    failed = Signal(int, str)


class _TableLoadResult:
    __slots__ = ("conn", "cursor", "headers", "first_rows")

    def __init__(self, conn: sqlite3.Connection, cursor: sqlite3.Cursor,
                 headers: list[str], first_rows: list[tuple]) -> None:
        self.conn = conn
        self.cursor = cursor
        self.headers = headers
        self.first_rows = first_rows


class _TableLoadRunnable(QRunnable):
    """Runs ``SELECT *`` (with optional ORDER BY) and the first batch on a pool thread."""

    def __init__(
        self,
        filepath: str,
        table: str,
        generation: int,
        batch: int,
        sort_column: Optional[str] = None,
        sort_ascending: bool = True,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _TableLoadSignals()
        self._filepath = filepath
        self._table = table
        self._generation = generation
        self._batch = batch
        self._sort_column = sort_column
        self._sort_ascending = sort_ascending
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                try:
                    self._conn.interrupt()
                except sqlite3.Error:
                    pass

    def run(self) -> None:
        conn: Optional[sqlite3.Connection] = None
        cur: Optional[sqlite3.Cursor] = None
        try:
            with self._lock:
                if self._cancelled:
                    return
                conn = open_read_only(self._filepath).connection
                self._conn = conn
            cur = conn.cursor()
            sql, params = build_table_select_sql(
                self._table,
                sort_column=self._sort_column,
                sort_ascending=self._sort_ascending,
            )
            cur.execute(sql, params)
            headers = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(self._batch)
        except sqlite3.Error as exc:
            if cur is not None:
                try:
                    cur.close()
                except sqlite3.Error:
                    pass
            with self._lock:
                self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            if not self._cancelled:
                self.signals.failed.emit(self._generation, str(exc))
            return
        with self._lock:
            cancelled = self._cancelled
            self._conn = None
        if cancelled:
            try:
                cur.close()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass
            return
        try:
            self.signals.loaded.emit(self._generation, _TableLoadResult(conn, cur, headers, rows))
        except RuntimeError:
            try:
                cur.close()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass


class _TableSearchSignals(QObject):
    finished = Signal(int, object)  # (generation, _TableSearchResult)
    failed = Signal(int, str)


class _TableSearchResult:
    __slots__ = ("headers", "rows", "match_cells", "truncated")

    def __init__(
        self,
        headers: list[str],
        rows: list[tuple[Any, ...]],
        match_cells: list[tuple[int, int]],
        truncated: bool = False,
    ) -> None:
        self.headers = headers
        self.rows = rows
        self.match_cells = match_cells
        self.truncated = truncated


class _TableSearchRunnable(QRunnable):
    """Full-table parameterized background ``LIKE`` search with generation & interrupt cancel."""

    def __init__(
        self,
        filepath: str,
        table: str,
        columns: Sequence[str],
        query: str,
        generation: int,
        *,
        case_sensitive: bool = False,
        whole_word: bool = False,
        is_regex: bool = False,
        sort_column: Optional[str] = None,
        sort_ascending: bool = True,
        max_rows: int = MAX_TABLE_SEARCH_ROWS,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _TableSearchSignals()
        self._filepath = filepath
        self._table = table
        self._columns = list(columns)
        self._query = query
        self._generation = generation
        self._case_sensitive = case_sensitive
        self._whole_word = whole_word
        self._is_regex = is_regex
        self._sort_column = sort_column
        self._sort_ascending = sort_ascending
        self._max_rows = max_rows
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                try:
                    self._conn.interrupt()
                except sqlite3.Error:
                    pass

    def run(self) -> None:
        try:
            pattern = compile_query(
                self._query,
                case_sensitive=self._case_sensitive,
                whole_word=self._whole_word,
                is_regex=self._is_regex,
            )
        except re.error as exc:
            self.signals.failed.emit(self._generation, f"regex:{exc}")
            return

        conn: Optional[sqlite3.Connection] = None
        cur: Optional[sqlite3.Cursor] = None
        try:
            with self._lock:
                if self._cancelled:
                    return
                conn = open_read_only(self._filepath).connection
                self._conn = conn

            cur = conn.cursor()
            cols = list(self._columns)
            if not cols:
                probe = conn.execute(f"SELECT * FROM {quote_sqlite_identifier(self._table)} LIMIT 0")
                cols = [d[0] for d in probe.description] if probe.description else []
                probe.close()

            # Use SQLite parameterized LIKE pre-filter for non-regex searches so
            # SQLite filters across the entire table instead of only loaded rows.
            like_query = None if self._is_regex else self._query
            sql, params = build_table_select_sql(
                self._table,
                cols,
                search_text=like_query,
                sort_column=self._sort_column,
                sort_ascending=self._sort_ascending,
            )
            cur.execute(sql, params)
            headers = [d[0] for d in cur.description] if cur.description else cols
            rows: list[tuple[Any, ...]] = []
            match_cells: list[tuple[int, int]] = []
            truncated = False

            while True:
                if self._cancelled:
                    return
                batch = cur.fetchmany(500)
                if not batch:
                    break
                for raw_row in batch:
                    if self._cancelled:
                        return
                    row_matches: list[int] = []
                    for c_idx, cell in enumerate(raw_row):
                        disp = _format_cell_value(cell)
                        if pattern.search(disp):
                            row_matches.append(c_idx)
                    # If SQLite LIKE matched a row (e.g. case-insensitive) but
                    # case_sensitive/whole_word/regex didn't match, skip the row.
                    if not row_matches:
                        continue
                    if len(rows) >= self._max_rows:
                        truncated = True
                        break
                    r_idx = len(rows)
                    rows.append(tuple(raw_row))
                    for c_idx in row_matches:
                        match_cells.append((r_idx, c_idx))
                if truncated:
                    break

            if not self._cancelled:
                self.signals.finished.emit(
                    self._generation,
                    _TableSearchResult(headers, rows, match_cells, truncated),
                )
        except sqlite3.OperationalError as exc:
            if not self._cancelled and "interrupted" not in str(exc).lower():
                self.signals.failed.emit(self._generation, str(exc))
        except sqlite3.Error as exc:
            if not self._cancelled:
                self.signals.failed.emit(self._generation, str(exc))
        finally:
            if cur is not None:
                try:
                    cur.close()
                except sqlite3.Error:
                    pass
            with self._lock:
                self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass


class _RowCountSignals(QObject):
    counted = Signal(int, str, int)  # (generation, object name, row count)


class _RowCountRunnable(QRunnable):
    """Count rows of each table/view on a pool thread using its own connection.

    ``count(*)`` scans the whole table, so large databases would freeze the
    viewer if this ran during ``load()``.  :meth:`cancel` stops between
    objects and interrupts a running count.
    """

    def __init__(self, filepath: str, names: Sequence[str], generation: int) -> None:
        super().__init__()
        self.setAutoDelete(True)  # the pool owns it; cancel() only touches Python state
        self.signals = _RowCountSignals()
        self._filepath = filepath
        self._names = list(names)
        self._generation = generation
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                self._conn.interrupt()

    def run(self) -> None:
        with self._lock:
            if self._cancelled:
                return
            try:
                self._conn = _open_read_only(self._filepath)
            except sqlite3.Error as exc:
                _log.debug("Row count connection failed for %s: %s", self._filepath, exc)
                self._conn = None
        conn = self._conn
        try:
            for name in self._names:
                if self._cancelled:
                    return
                count = ROW_COUNT_UNKNOWN
                if conn is not None:
                    try:
                        escaped_name = name.replace('"', '""')
                        row = conn.execute(f'SELECT count(*) FROM "{escaped_name}"').fetchone()
                        count = int(row[0]) if row else ROW_COUNT_UNKNOWN
                    except sqlite3.Error:
                        count = ROW_COUNT_UNKNOWN
                if self._cancelled:
                    return
                self.signals.counted.emit(self._generation, name, count)
        finally:
            with self._lock:
                self._conn = None
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass


def _object_item_text(obj_type: str, name: str, count: int) -> str:
    type_tag = "[T]" if obj_type == "table" else "[V]"
    count_str = f" ({count:,})" if count >= 0 else ""
    return f"{type_tag} {name}{count_str}"


class SqlitePanel(BaseViewerPanel):
    """Panel providing structured schema, data browsing, full-table search, export, and read-only SQL console."""

    SUPPORTED_EXTENSIONS = frozenset({".sqlite", ".sqlite3", ".db"})

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS

    #: Databases larger than this query tables on a pool thread.
    ASYNC_TABLE_LOAD_SIZE: int = 8 * 1024 * 1024

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqlitePanel")

        self.filepath: str = ""
        self._conn: Optional[sqlite3.Connection] = None
        self._active_cursor: Optional[sqlite3.Cursor] = None
        self._current_table: Optional[str] = None
        self._current_headers: list[str] = []
        self._no_data_state: bool = False
        self._all_objects: list[tuple[str, str, int, str]] = []  # (type, name, row_count, ddl)
        self._count_generation = 0
        self._count_job: Optional[_RowCountRunnable] = None
        self._snapshot_mode: bool = False
        self._table_generation: int = 0
        self._table_conn: Optional[sqlite3.Connection] = None
        self._table_job: Optional[_TableLoadRunnable] = None
        self._table_jobs: dict[int, QObject] = {}

        # Sort & full-table background LIKE search state
        self._sort_column: Optional[str] = None
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder
        self._search_generation: int = 0
        self._search_job: Optional[_TableSearchRunnable] = None
        self._search_signals: dict[int, QObject] = {}
        self._search_matches: list[tuple[int, int]] = []
        self._search_match_pos: int = -1
        self._active_search_query: str = ""
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DEBOUNCE_MS)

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
        """Apply theme-aware colors to error banner, secondary labels, and syntax highlighters."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                err_bg, err_border, err_fg = "#3b1d20", "#7f2f35", "#ffb4ab"
                secondary_fg = "#a7a7ad"
            else:
                err_bg, err_border, err_fg = "#ffebe9", "#ff8182", "#cf222e"
                secondary_fg = "#57606a"

            self.error_banner.setStyleSheet(
                f"QFrame#SqliteErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.left_header.setStyleSheet(f"font-weight: 600; color: {secondary_fg}; background: transparent;")
            self.row_count_label.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('footnote')}px; background: transparent;"
            )
            self.schema_explorer.apply_theme(dark)
            self.sql_console.apply_theme(dark)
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
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Error banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("SqliteErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        main_layout.addWidget(self.error_banner)

        # Read-only snapshot notice (kept apart from transient errors)
        self.notice_label = QLabel(self)
        self.notice_label.setObjectName("SqliteNotice")
        self.notice_label.setWordWrap(True)
        self.notice_label.setContentsMargins(*insets("lg", "xs"))
        self.notice_label.setStyleSheet("QLabel#SqliteNotice { background: rgba(10, 132, 255, 0.12); }")
        self.notice_label.hide()
        main_layout.addWidget(self.notice_label)

        # 2. Main horizontal splitter
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        main_layout.addWidget(self.splitter, 1)

        # Left panel: Search filter + Tables & Views List
        left_widget = QWidget(self.splitter)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(*insets("md", "md", "xs", "md"))
        left_layout.setSpacing(space("sm"))

        self.left_header = QLabel(tr("Tables & Views"), left_widget)
        left_layout.addWidget(self.left_header)

        self.filter_edit = QLineEdit(left_widget)
        self.filter_edit.setPlaceholderText(tr("Filter tables..."))
        self.filter_edit.setClearButtonEnabled(True)
        left_layout.addWidget(self.filter_edit)

        self.table_list = QListWidget(left_widget)
        self.table_list.setAlternatingRowColors(True)
        self.table_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        left_layout.addWidget(self.table_list, 1)
        self.splitter.addWidget(left_widget)

        # Right panel: Top bar + Tabs (Data / Schema / SQL Console)
        right_widget = QWidget(self.splitter)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(*insets("xs", "md", "md", "md"))
        right_layout.setSpacing(space("sm"))

        # Right top bar
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        self.table_title_label = QLabel(tr("No Table Selected"), right_widget)
        self.table_title_label.setStyleSheet(f"font-size: {font_px('callout')}px; font-weight: 600;")
        top_bar.addWidget(self.table_title_label)

        self.row_count_label = QLabel("", right_widget)
        top_bar.addWidget(self.row_count_label)
        top_bar.addStretch(1)

        self.btn_inspect_cell = QPushButton(tr("Inspect Cell…"), right_widget)
        self.btn_inspect_cell.setObjectName("SqliteInspectCellButton")
        top_bar.addWidget(self.btn_inspect_cell)

        self.btn_export = QPushButton(tr("Export…"), right_widget)
        self.btn_export.setObjectName("SqliteExportButton")
        self.export_menu = QMenu(self.btn_export)
        self.action_export_csv = QAction(tr("Export as CSV…"), self.export_menu)
        self.action_export_json = QAction(tr("Export as JSON…"), self.export_menu)
        self.action_export_sql = QAction(tr("Export as SQL (INSERT)…"), self.export_menu)
        self.export_menu.addAction(self.action_export_csv)
        self.export_menu.addAction(self.action_export_json)
        self.export_menu.addAction(self.action_export_sql)
        self.btn_export.setMenu(self.export_menu)
        top_bar.addWidget(self.btn_export)

        self.btn_toggle_ddl = QPushButton(tr("Show Schema DDL"), right_widget)
        self.btn_toggle_ddl.setCheckable(True)
        self.btn_toggle_ddl.setChecked(False)
        top_bar.addWidget(self.btn_toggle_ddl)
        right_layout.addLayout(top_bar)

        # Tabbed workspace: Data | Schema | SQL Console
        self.view_tabs = QTabWidget(right_widget)
        self.view_tabs.setObjectName("SqliteViewTabs")
        right_layout.addWidget(self.view_tabs, 1)

        # Tab 0: Data (Table view + optional inline DDL splitter)
        self.right_splitter = QSplitter(Qt.Orientation.Vertical, self.view_tabs)
        self.right_splitter.setChildrenCollapsible(False)

        self.table_view = QTableView(self.right_splitter)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        header = self.table_view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        self.table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.right_splitter.addWidget(self.table_view)

        # Inline DDL preview pane (preserved for toggle button compatibility)
        self.ddl_edit = QPlainTextEdit(self.right_splitter)
        self.ddl_edit.setReadOnly(True)
        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.ddl_edit.setFont(mono_font)
        self.ddl_edit.setPlaceholderText(tr("Schema definition (DDL) will appear here."))
        self.ddl_edit.hide()
        self.right_splitter.addWidget(self.ddl_edit)

        self.view_tabs.addTab(self.right_splitter, tr("Data"))

        # Tab 1: Structured Schema Explorer
        self.schema_explorer = SchemaExplorerWidget(self.view_tabs)
        self.view_tabs.addTab(self.schema_explorer, tr("Schema"))

        # Tab 2: Sandboxed Read-Only SQL Console
        self.sql_console = SqlQueryConsoleWidget(self.view_tabs)
        self.view_tabs.addTab(self.sql_console, tr("SQL Console"))

        self.splitter.addWidget(right_widget)
        self.splitter.setSizes([220, 680])

        # 3. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        main_layout.addWidget(self.search_bar)
        self._apply_theme()

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_table_filter)
        self.table_list.currentRowChanged.connect(self._on_table_selected)
        self.table_list.customContextMenuRequested.connect(self._show_table_context_menu)
        self.table_view.customContextMenuRequested.connect(self._show_cell_context_menu)
        self.table_view.doubleClicked.connect(self._on_cell_double_clicked)
        self.table_view.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.btn_toggle_ddl.toggled.connect(self._on_toggle_ddl)
        self.btn_inspect_cell.clicked.connect(self.inspect_current_cell)
        self.action_export_csv.triggered.connect(lambda: self._export_table_dialog("csv"))
        self.action_export_json.triggered.connect(lambda: self._export_table_dialog("json"))
        self.action_export_sql.triggered.connect(lambda: self._export_table_dialog("sql"))

        self._search_timer.timeout.connect(self._execute_table_search)
        self.search_bar.search_text_changed.connect(self._on_search_text_changed)
        self.search_bar.find_next_requested.connect(self._on_find_next)
        self.search_bar.find_prev_requested.connect(self._on_find_prev)
        self.search_bar.options_changed.connect(lambda *_: self._schedule_table_search(immediate=True))
        self.search_bar.closed.connect(self._on_search_closed)

        # Keyboard shortcuts
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        QShortcut(QKeySequence.StandardKey.Copy, self.table_view, self.copy_selection_to_clipboard)
        self._connect_theme_signal()

    # ------------------------------------------------------------------
    # Search (full-table background parameterized LIKE + match stepping)
    # ------------------------------------------------------------------

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        if self._active_search_query:
            self._active_search_query = ""
            self._cancel_table_search()
            if self._current_table:
                self._reload_current_table()
        self.table_view.setFocus()

    def _on_search_text_changed(self, text: str) -> None:
        if not text:
            self._cancel_table_search()
            self.search_bar.set_match_info(0, 0)
            if self._active_search_query and self._current_table:
                self._active_search_query = ""
                self._reload_current_table()
            return
        self._schedule_table_search(immediate=False)

    def _schedule_table_search(self, *, immediate: bool = False) -> None:
        if not self._current_table or not self.filepath:
            return
        self._search_timer.stop()
        if immediate:
            self._execute_table_search()
        else:
            self._search_timer.start()

    def search_table_full(self, query: str) -> None:
        """Run a full-table background parameterized ``LIKE`` search for *query* immediately."""
        self.search_bar.search_input.blockSignals(True)
        try:
            self.search_bar.search_input.setText(query)
        finally:
            self.search_bar.search_input.blockSignals(False)
        if not query:
            self._cancel_table_search()
            self.search_bar.set_match_info(0, 0)
            if self._active_search_query and self._current_table:
                self._active_search_query = ""
                self._reload_current_table()
            return
        self._execute_table_search()

    def _execute_table_search(self) -> None:
        text = self.search_bar.search_input.text()
        if not text or not self._current_table or not self.filepath:
            self.search_bar.set_match_info(0, 0)
            return

        # Validate regex early before dispatching worker
        try:
            compile_query(
                text,
                case_sensitive=self.search_bar.case_sensitive,
                whole_word=self.search_bar.whole_word,
                is_regex=self.search_bar.is_regex,
            )
        except re.error as exc:
            self.search_bar.set_match_info(0, 0)
            self.search_bar.set_regex_error(str(exc))
            return

        self._cancel_table_search()
        self._active_search_query = text
        gen = self._search_generation
        job = _TableSearchRunnable(
            self.filepath,
            self._current_table,
            self._current_headers,
            text,
            gen,
            case_sensitive=self.search_bar.case_sensitive,
            whole_word=self.search_bar.whole_word,
            is_regex=self.search_bar.is_regex,
            sort_column=self._sort_column,
            sort_ascending=self._sort_order == Qt.SortOrder.AscendingOrder,
        )
        self._search_job = job
        self._search_signals[gen] = job.signals
        job.signals.finished.connect(self._on_table_search_finished, Qt.ConnectionType.QueuedConnection)
        job.signals.failed.connect(self._on_table_search_failed, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _cancel_table_search(self) -> None:
        self._search_timer.stop()
        self._search_generation += 1
        job = self._search_job
        self._search_job = None
        if job is not None:
            job.cancel()
        self._search_matches.clear()
        self._search_match_pos = -1

    @property
    def is_searching(self) -> bool:
        return self._search_job is not None

    def _on_table_search_finished(self, generation: int, result: object) -> None:
        self._search_signals.pop(generation, None)
        if generation != self._search_generation or not isinstance(result, _TableSearchResult):
            return
        self._search_job = None
        self._set_model(None)
        self._close_active_cursor()

        raw_rows = list(result.rows)
        display_rows = ([_format_cell_value(cell) for cell in row] for row in raw_rows)
        model = SqliteTableModel(
            display_rows,
            raw_rows,
            batch_size=500,
            headers=result.headers,
            parent=self,
        )
        self._set_model(model)
        self._resize_table_columns(model)

        self._search_matches = list(result.match_cells)
        if not self._search_matches:
            self._search_match_pos = -1
            self.search_bar.set_match_info(0, 0)
            self.row_count_label.setText(safe_tr("%d matching rows", 0))
            return

        self._search_match_pos = 0
        self._focus_search_match(0)
        suffix = "+" if result.truncated else ""
        self.row_count_label.setText(safe_tr("%d%s matching rows", len(raw_rows), suffix))

    def _on_table_search_failed(self, generation: int, message: str) -> None:
        self._search_signals.pop(generation, None)
        if generation != self._search_generation:
            return
        self._search_job = None
        if message.startswith("regex:"):
            self.search_bar.set_match_info(0, 0)
            self.search_bar.set_regex_error(message[6:])
        else:
            self._show_error(safe_tr("Search failed: %s", message))

    def _focus_search_match(self, pos: int) -> None:
        model = self.table_view.model()
        if not self._search_matches or model is None:
            self.search_bar.set_match_info(0, 0)
            return
        pos = pos % len(self._search_matches)
        self._search_match_pos = pos
        r, c = self._search_matches[pos]
        while r >= model.rowCount() and model.canFetchMore():
            model.fetchMore()
        if r < model.rowCount() and c < model.columnCount():
            idx = model.index(r, c)
            self.table_view.setCurrentIndex(idx)
            self.table_view.scrollTo(idx)
        self.search_bar.set_match_info(pos + 1, len(self._search_matches))

    def _on_find_next(self) -> None:
        text = self.search_bar.search_input.text()
        if not text:
            return
        if text != self._active_search_query or self._search_timer.isActive():
            self._schedule_table_search(immediate=True)
            return
        if self._search_matches:
            self._focus_search_match(self._search_match_pos + 1)

    def _on_find_prev(self) -> None:
        text = self.search_bar.search_input.text()
        if not text:
            return
        if text != self._active_search_query or self._search_timer.isActive():
            self._schedule_table_search(immediate=True)
            return
        if self._search_matches:
            self._focus_search_match(self._search_match_pos - 1)

    #: Upper bound of cells scanned per in-memory search fallback.
    MAX_SEARCH_CELLS = 500_000

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Find *text* in loaded rows synchronously; falls back to full-table LIKE search when needed."""
        model = self.table_view.model()
        if not text or not model:
            self.search_bar.set_match_info(0, 0)
            return
        try:
            pattern = compile_query(
                text,
                case_sensitive=self.search_bar.case_sensitive,
                whole_word=self.search_bar.whole_word,
                is_regex=self.search_bar.is_regex,
            )
        except re.error as exc:
            self.search_bar.set_match_info(0, 0)
            self.search_bar.set_regex_error(str(exc))
            return

        rows = model.rowCount()
        cols = model.columnCount()
        matches: list[tuple[int, int]] = []
        scanned = 0
        for r in range(rows):
            for c in range(cols):
                value = model.data(model.index(r, c), Qt.ItemDataRole.DisplayRole)
                if value is not None and pattern.search(str(value)):
                    matches.append((r, c))
            scanned += cols
            if scanned >= self.MAX_SEARCH_CELLS:
                break
        if not matches:
            if model.canFetchMore():
                self.search_table_full(text)
            else:
                self.search_bar.set_match_info(0, 0)
            return

        current_idx = self.table_view.currentIndex()
        current = (current_idx.row(), current_idx.column()) if current_idx.isValid() else None
        if current is None:
            pos = 0 if forward else len(matches) - 1
        elif forward:
            pos = next((k for k, m in enumerate(matches) if m > current), 0)
        else:
            pos = next(
                (k for k in range(len(matches) - 1, -1, -1) if matches[k] < current),
                len(matches) - 1,
            )
        r, c = matches[pos]
        idx = model.index(r, c)
        self.table_view.setCurrentIndex(idx)
        self.table_view.scrollTo(idx)
        self.search_bar.set_match_info(pos + 1, len(matches))

    # ------------------------------------------------------------------
    # Clickable column ORDER BY sorting
    # ------------------------------------------------------------------

    @property
    def sort_column(self) -> Optional[str]:
        return self._sort_column

    @property
    def sort_order(self) -> Qt.SortOrder:
        return self._sort_order

    def _on_header_clicked(self, logical_index: int) -> None:
        if not self._current_table or logical_index < 0 or logical_index >= len(self._current_headers):
            return
        col_name = self._current_headers[logical_index]
        if self._sort_column == col_name:
            self._sort_order = (
                Qt.SortOrder.DescendingOrder
                if self._sort_order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            self._sort_column = col_name
            self._sort_order = Qt.SortOrder.AscendingOrder
        self.table_view.horizontalHeader().setSortIndicator(logical_index, self._sort_order)

        if self._active_search_query:
            self._execute_table_search()
        else:
            self._reload_current_table()

    # ------------------------------------------------------------------
    # Cell / BLOB Inspector & Export
    # ------------------------------------------------------------------

    def _get_cell_for_inspection(self, index: QModelIndex) -> Optional[tuple[str, Any]]:
        model = self.table_view.model()
        if not index.isValid() or model is None:
            return None
        col = index.column()
        col_name = self._current_headers[col] if 0 <= col < len(self._current_headers) else f"col_{col}"
        if isinstance(model, SqliteTableModel):
            return col_name, model.raw_value(index.row(), col)
        return col_name, model.data(index, Qt.ItemDataRole.DisplayRole)

    def create_cell_inspector(self, index: QModelIndex) -> Optional[CellBlobInspectorDialog]:
        """Build a ``CellBlobInspectorDialog`` for *index* without blocking."""
        cell = self._get_cell_for_inspection(index)
        if cell is None:
            return None
        col_name, raw_val = cell
        return CellBlobInspectorDialog(col_name, raw_val, self)

    def _on_cell_double_clicked(self, index: QModelIndex) -> None:
        dlg = self.create_cell_inspector(index)
        if dlg is not None:
            dlg.exec()

    def inspect_current_cell(self) -> None:
        """Open the Cell / BLOB Inspector for the currently focused table cell."""
        idx = self.table_view.currentIndex()
        if not idx.isValid():
            model = self.table_view.model()
            if model is not None and model.rowCount() > 0 and model.columnCount() > 0:
                idx = model.index(0, 0)
            else:
                return
        self._on_cell_double_clicked(idx)

    def export_current_table(self, fmt: str, target_path: str) -> int:
        """Export the current table (respecting active search & ORDER BY) to CSV, JSON, or SQL."""
        if not self.filepath or not self._current_table:
            return 0
        headers, rows_iter = stream_table_rows(
            self.filepath,
            self._current_table,
            columns=self._current_headers,
            search_text=self._active_search_query or None,
            sort_column=self._sort_column,
            sort_ascending=self._sort_order == Qt.SortOrder.AscendingOrder,
        )
        if fmt == "csv":
            return export_to_csv(target_path, headers, rows_iter)
        if fmt == "json":
            return export_to_json(target_path, headers, rows_iter)
        if fmt == "sql":
            return export_to_sql(target_path, self._current_table, headers, rows_iter)
        raise ValueError(f"Unsupported export format: {fmt}")

    def _export_table_dialog(self, fmt: str) -> None:
        if not self._current_table:
            return
        safe_base = re.sub(r"[^\w.-]+", "_", self._current_table)
        filters = {
            "csv": (tr("Export Table as CSV"), f"{safe_base}.csv", tr("CSV Files (*.csv);;All Files (*)")),
            "json": (tr("Export Table as JSON"), f"{safe_base}.json", tr("JSON Files (*.json);;All Files (*)")),
            "sql": (tr("Export Table as SQL"), f"{safe_base}.sql", tr("SQL Files (*.sql);;All Files (*)")),
        }
        title, default_name, file_filter = filters[fmt]
        path, _ = QFileDialog.getSaveFileName(self, title, default_name, file_filter)
        if not path:
            return
        try:
            self.export_current_table(fmt, path)
        except Exception as exc:
            _log.warning("Export failed for table %s: %s", self._current_table, exc)
            self._show_error(safe_tr("Export failed: %s", str(exc)))

    # ------------------------------------------------------------------
    # Clipboard & Context Menus
    # ------------------------------------------------------------------

    def copy_selection_to_clipboard(self) -> None:
        """Copy selected table cells to clipboard as Tab-Separated Values (TSV)."""
        selection_model = self.table_view.selectionModel()
        if not selection_model or not selection_model.hasSelection():
            return

        indexes = selection_model.selectedIndexes()
        if not indexes:
            return

        rows = sorted(set(idx.row() for idx in indexes))
        cols = sorted(set(idx.column() for idx in indexes))
        idx_set = {(idx.row(), idx.column()): idx for idx in indexes}

        model = self.table_view.model()
        lines = []
        for r in rows:
            row_vals = []
            for c in cols:
                idx = idx_set.get((r, c))
                if idx is not None:
                    val = str(model.data(idx, Qt.ItemDataRole.DisplayRole) or "")
                else:
                    val = ""
                row_vals.append(val)
            lines.append("\t".join(row_vals))

        tsv_data = "\n".join(lines)
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(tsv_data)

    def _show_cell_context_menu(self, pos) -> None:
        index = self.table_view.indexAt(pos)
        menu = QMenu(self)

        if index.isValid():
            action_inspect = QAction(tr("Inspect Cell / BLOB…"), menu)
            action_inspect.triggered.connect(lambda: self._on_cell_double_clicked(index))
            menu.addAction(action_inspect)

            val = str(self.table_view.model().data(index, Qt.ItemDataRole.DisplayRole) or "")
            action_copy_cell = QAction(tr("Copy Cell Value"), menu)
            action_copy_cell.triggered.connect(lambda: self._copy_to_clipboard(val))
            menu.addAction(action_copy_cell)

        action_copy_sel = QAction(tr("Copy Selection (TSV)"), menu)
        action_copy_sel.setShortcut(QKeySequence.StandardKey.Copy)
        action_copy_sel.triggered.connect(self.copy_selection_to_clipboard)
        menu.addAction(action_copy_sel)

        menu.exec(self.table_view.viewport().mapToGlobal(pos))

    def _show_table_context_menu(self, pos) -> None:
        item = self.table_list.itemAt(pos)
        if not item:
            return

        table_name = item.data(Qt.ItemDataRole.UserRole)
        if not table_name:
            return

        menu = QMenu(self)
        action_query = QAction(tr("Query in SQL Console"), menu)
        action_query.triggered.connect(lambda: self._open_table_in_sql_console(str(table_name)))
        menu.addAction(action_query)

        action_copy_name = QAction(tr("Copy Table Name"), menu)
        action_copy_name.triggered.connect(lambda: self._copy_to_clipboard(str(table_name)))
        menu.addAction(action_copy_name)

        obj_meta = next((m for m in self._all_objects if m[1] == table_name), None)
        if obj_meta and obj_meta[3]:
            ddl = obj_meta[3]
            action_copy_ddl = QAction(tr("Copy DDL (Schema)"), menu)
            action_copy_ddl.triggered.connect(lambda: self._copy_to_clipboard(ddl))
            menu.addAction(action_copy_ddl)

        menu.exec(self.table_list.viewport().mapToGlobal(pos))

    def _open_table_in_sql_console(self, table_name: str) -> None:
        quoted = quote_sqlite_identifier(table_name)
        self.sql_console.set_query(f"SELECT * FROM {quoted} LIMIT 100;")
        self.view_tabs.setCurrentWidget(self.sql_console)
        self.sql_console.editor.setFocus()

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _on_toggle_ddl(self, checked: bool) -> None:
        self.ddl_edit.setVisible(checked)
        self.btn_toggle_ddl.setText(tr("Hide Schema DDL") if checked else tr("Show Schema DDL"))
        if checked:
            self.right_splitter.setSizes([450, 150])

    # ------------------------------------------------------------------
    # Database loading & table navigation
    # ------------------------------------------------------------------

    def load(self, filepath: str) -> None:
        self._release_data_source()
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.table_list.clear()
        self.ddl_edit.clear()
        self.schema_explorer.clear()
        self._all_objects.clear()
        self._current_table = None
        self._current_headers = []
        self._sort_column = None
        self._sort_order = Qt.SortOrder.AscendingOrder
        self._active_search_query = ""
        self._no_data_state = False

        try:
            st = os.stat(filepath)
        except OSError:
            self._show_error(tr("Database file is empty or missing."))
            self._load_empty_table()
            return

        if not stat.S_ISREG(st.st_mode):
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            self._load_empty_table()
            return

        if st.st_size == 0:
            self._show_error(tr("Database file is empty or missing."))
            self._load_empty_table()
            return

        try:
            # Open read-only to avoid lock contention
            opened = open_read_only(filepath)
            self._conn = opened.connection
            self._snapshot_mode = opened.snapshot
            self._update_notice()
            self.sql_console.set_database(filepath)

            cur = self._conn.cursor()
            cur.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
                "ORDER BY CASE type WHEN 'table' THEN 1 ELSE 2 END, name ASC"
            )
            rows = cur.fetchall()

            # Row counts are filled in by a background worker (see _start_row_counts).
            for obj_type, name, sql in rows:
                self._all_objects.append((obj_type, name, ROW_COUNT_PENDING, sql or ""))

            cur.close()

            if not self._all_objects:
                self._show_error(tr("Database contains no tables or views."))
                self._release_data_source()
                self._load_empty_table()
                return

            self._populate_table_list()
            if self.table_list.count() > 0:
                self.table_list.setCurrentRow(0)
            self._start_row_counts(filepath)

        except (sqlite3.DatabaseError, sqlite3.OperationalError, Exception) as e:
            _log.warning("Failed to read SQLite database %s: %s", filepath, e)
            self._show_error(safe_tr("Could not open SQLite database: %s", str(e)))
            self._release_data_source()
            self._load_empty_table()

    def _populate_table_list(self) -> None:
        self.table_list.clear()
        filter_text = self.filter_edit.text().strip().lower()

        for obj_type, name, count, _ in self._all_objects:
            if filter_text and filter_text not in name.lower():
                continue

            item = QListWidgetItem(_object_item_text(obj_type, name, count))
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.table_list.addItem(item)

    def _start_row_counts(self, filepath: str) -> None:
        self._cancel_row_counts()
        names = [name for _, name, _, _ in self._all_objects]
        if not names:
            return
        job = _RowCountRunnable(filepath, names, self._count_generation)
        job.signals.counted.connect(self._on_row_counted, Qt.ConnectionType.QueuedConnection)
        self._count_job = job
        QThreadPool.globalInstance().start(job)

    def _cancel_row_counts(self) -> None:
        """Stop the running count job; its late results are ignored via the generation."""
        self._count_generation += 1
        job = self._count_job
        self._count_job = None
        if job is not None:
            job.cancel()

    def _on_row_counted(self, generation: int, name: str, count: int) -> None:
        if generation != self._count_generation:
            return
        for idx, (obj_type, obj_name, _, ddl) in enumerate(self._all_objects):
            if obj_name == name:
                self._all_objects[idx] = (obj_type, obj_name, count, ddl)
                break
        else:
            return
        for idx in range(self.table_list.count()):
            item = self.table_list.item(idx)
            if item.data(Qt.ItemDataRole.UserRole) == name:
                item.setText(_object_item_text(obj_type, name, count))
                break
        if self._current_table == name and not self._active_search_query:
            self._set_row_count_label(count)

    def _set_row_count_label(self, row_count: int) -> None:
        if row_count >= 0:
            self.row_count_label.setText(safe_tr("%d rows", row_count))
        else:
            self.row_count_label.setText("")

    def _apply_table_filter(self) -> None:
        current_name = self._current_table
        self._populate_table_list()
        if current_name:
            for idx in range(self.table_list.count()):
                item = self.table_list.item(idx)
                if item.data(Qt.ItemDataRole.UserRole) == current_name:
                    self.table_list.setCurrentRow(idx)
                    return
        if self.table_list.count() > 0:
            self.table_list.setCurrentRow(0)

    def _on_table_selected(self, row: int) -> None:
        if row < 0:
            return
        item = self.table_list.item(row)
        if not item:
            return
        table_name = item.data(Qt.ItemDataRole.UserRole)
        self._switch_to_table(table_name)

    def _update_notice(self) -> None:
        if self._snapshot_mode:
            self.notice_label.setText(tr(
                "Opened as a read-only snapshot: this database uses write-ahead logging in a "
                "folder you cannot write to, so changes not yet checkpointed are not shown."))
            self.notice_label.show()
        else:
            self.notice_label.hide()

    def _switch_to_table(self, table_name: str) -> None:
        if not self._conn or not table_name:
            return

        # A failure or search on the previous table must not linger over this one.
        self.error_banner.hide()
        self._cancel_table_search()
        self._active_search_query = ""
        self._sort_column = None
        self._sort_order = Qt.SortOrder.AscendingOrder
        self.table_view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)

        self._no_data_state = False
        self._current_table = table_name

        obj_meta = next((m for m in self._all_objects if m[1] == table_name), None)
        obj_type = obj_meta[0] if obj_meta else "table"
        row_count = obj_meta[2] if obj_meta else -1
        ddl = obj_meta[3] if obj_meta else ""

        self.table_title_label.setText(f"{table_name} ({obj_type.upper()})")
        self._set_row_count_label(row_count)

        self.ddl_edit.setPlainText(ddl)
        try:
            self.schema_explorer.set_schema(load_table_schema(self._conn, table_name, ddl=ddl))
        except Exception as exc:
            _log.debug("Failed to populate schema explorer for %s: %s", table_name, exc)
            self.schema_explorer.clear()

        self._reload_current_table()

    def _reload_current_table(self) -> None:
        table_name = self._current_table
        if not self._conn or not table_name:
            return

        self._set_model(None)
        self._close_active_cursor()
        self._cancel_table_job()

        if self._load_tables_in_background():
            self._start_table_job(table_name)
            return

        try:
            cur = self._conn.cursor()
            sql, params = build_table_select_sql(
                table_name,
                sort_column=self._sort_column,
                sort_ascending=self._sort_order == Qt.SortOrder.AscendingOrder,
            )
            cur.execute(sql, params)
            headers = [desc[0] for desc in cur.description] if cur.description else []
            self._current_headers = list(headers)
            self._show_table_rows(cur, headers, [])
        except Exception as e:
            _log.warning("Failed to query table %s: %s", table_name, e)
            self._show_error(safe_tr("Error loading table data: %s", str(e)))
            self._load_empty_table()

    def _load_tables_in_background(self) -> bool:
        try:
            return os.path.getsize(self.filepath) > self.ASYNC_TABLE_LOAD_SIZE
        except OSError:  # Unknown size: query synchronously as before.
            return False

    def _cancel_table_job(self) -> None:
        self._table_generation += 1
        job = self._table_job
        self._table_job = None
        if job is not None:
            job.cancel()
        self._table_jobs.clear()

    def _start_table_job(self, table_name: str) -> None:
        generation = self._table_generation
        job = _TableLoadRunnable(
            self.filepath,
            table_name,
            generation,
            500,
            sort_column=self._sort_column,
            sort_ascending=self._sort_order == Qt.SortOrder.AscendingOrder,
        )
        self._table_job = job
        job.signals.loaded.connect(self._on_table_loaded, Qt.ConnectionType.QueuedConnection)
        job.signals.failed.connect(self._on_table_failed, Qt.ConnectionType.QueuedConnection)
        self._table_jobs[generation] = job.signals
        self.row_count_label.setText(tr("Loading…"))
        QThreadPool.globalInstance().start(job)

    def _on_table_loaded(self, generation: int, result: object) -> None:
        self._table_jobs.pop(generation, None)
        if not isinstance(result, _TableLoadResult):
            return
        if generation != self._table_generation or self._conn is None:
            result.conn.close()  # superseded: drop the stale reader
            return
        self._close_table_conn()
        self._table_conn = result.conn
        self._current_headers = list(result.headers)
        obj_meta = next((m for m in self._all_objects if m[1] == self._current_table), None)
        self._set_row_count_label(obj_meta[2] if obj_meta else -1)
        self._show_table_rows(result.cursor, result.headers, result.first_rows)

    def _on_table_failed(self, generation: int, message: str) -> None:
        self._table_jobs.pop(generation, None)
        if generation != self._table_generation:
            return
        self._show_error(safe_tr("Error loading table data: %s", message))
        self._load_empty_table()

    def _close_table_conn(self) -> None:
        conn = self._table_conn
        self._table_conn = None
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    def _resize_table_columns(self, model: VirtualSpreadsheetModel) -> None:
        cols = min(model.columnCount(), 50)
        for c in range(cols):
            self.table_view.resizeColumnToContents(c)
            if self.table_view.columnWidth(c) < 60:
                self.table_view.setColumnWidth(c, 60)
            elif self.table_view.columnWidth(c) > 300:
                self.table_view.setColumnWidth(c, 300)

    def _show_table_rows(self, cur: sqlite3.Cursor, headers: list[str], first_rows: list[tuple]) -> None:
        self._active_cursor = cur
        raw_rows: list[tuple[Any, ...]] = []
        try:
            def row_generator() -> Iterator[list[str]]:
                try:
                    for row in first_rows:
                        raw_rows.append(tuple(row))
                        yield [_format_cell_value(cell) for cell in row]
                    while True:
                        batch = cur.fetchmany(500)
                        if not batch:
                            break
                        for row in batch:
                            raw_rows.append(tuple(row))
                            yield [_format_cell_value(cell) for cell in row]
                finally:
                    try:
                        cur.close()
                    except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                        _log.debug("Failed to close SQLite cursor: %s", exc)

            model = SqliteTableModel(
                row_generator(),
                raw_rows,
                batch_size=500,
                headers=headers,
                parent=self,
            )
            self._set_model(model)
            self._resize_table_columns(model)

        except Exception as e:
            _log.warning("Failed to show table %s: %s", self._current_table, e)
            self._show_error(safe_tr("Error loading table data: %s", str(e)))
            self._load_empty_table()

    def _load_empty_table(self) -> None:
        def empty_gen() -> Iterator[list[str]]:
            return iter([])

        model = SqliteTableModel(empty_gen(), [], batch_size=50, headers=[], parent=self)
        self._set_model(model)
        self._close_active_cursor()
        self._no_data_state = True
        self.table_title_label.setText(tr("No Data"))
        self.row_count_label.setText("")

    def _set_model(self, model: Optional[VirtualSpreadsheetModel]) -> None:
        """Detach and retire models owned exclusively by this panel."""
        old_model = self.table_view.model()
        if old_model is model:
            return
        old_selection = self.table_view.selectionModel()
        self.table_view.setModel(model)
        if old_selection is not None and old_selection.parent() is self.table_view:
            old_selection.deleteLater()
        if isinstance(old_model, VirtualSpreadsheetModel) and old_model.parent() is self:
            old_model.close()
            old_model.deleteLater()

    def _close_active_cursor(self) -> None:
        cursor = self._active_cursor
        self._active_cursor = None
        if cursor is not None:
            try:
                cursor.close()
            except sqlite3.Error:
                pass

    def _release_data_source(self) -> None:
        """Release readers before their connection without resetting user filters."""
        self._cancel_row_counts()
        self._cancel_table_search()
        self._cancel_table_job()
        self.sql_console.cleanup()
        self._set_model(None)
        self._close_active_cursor()
        self._close_table_conn()
        connection = self._conn
        self._conn = None
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass

    def cleanup(self) -> None:
        """Close readers and release all rows before resetting the panel UI."""
        super().cleanup()
        self._disconnect_theme_signal()
        self._release_data_source()
        self._all_objects.clear()
        self._current_table = None
        self._current_headers = []
        self._sort_column = None
        self._active_search_query = ""
        self._no_data_state = False
        self._snapshot_mode = False
        self.notice_label.hide()
        self.table_list.clear()
        self.ddl_edit.clear()
        self.schema_explorer.clear()
        self.filter_edit.clear()
        self.search_bar.clear_search()
        self.search_bar.hide()

    def retranslate_ui(self) -> None:
        self.left_header.setText(tr("Tables & Views"))
        self.filter_edit.setPlaceholderText(tr("Filter tables..."))
        self.ddl_edit.setPlaceholderText(tr("Schema definition (DDL) will appear here."))
        self.btn_inspect_cell.setText(tr("Inspect Cell…"))
        self.btn_export.setText(tr("Export…"))
        self.action_export_csv.setText(tr("Export as CSV…"))
        self.action_export_json.setText(tr("Export as JSON…"))
        self.action_export_sql.setText(tr("Export as SQL (INSERT)…"))
        self.view_tabs.setTabText(0, tr("Data"))
        self.view_tabs.setTabText(1, tr("Schema"))
        self.view_tabs.setTabText(2, tr("SQL Console"))
        self.schema_explorer.retranslate_ui()
        self.sql_console.retranslate_ui()
        self.search_bar.retranslate_ui()
        if self._current_table is None:
            self.table_title_label.setText(tr("No Data") if self._no_data_state else tr("No Table Selected"))
            self.row_count_label.setText("")
        else:
            obj_meta = next((m for m in self._all_objects if m[1] == self._current_table), None)
            row_count = obj_meta[2] if obj_meta else ROW_COUNT_UNKNOWN
            self._set_row_count_label(row_count)
        if self.btn_toggle_ddl.isChecked():
            self.btn_toggle_ddl.setText(tr("Hide Schema DDL"))
        else:
            self.btn_toggle_ddl.setText(tr("Show Schema DDL"))
