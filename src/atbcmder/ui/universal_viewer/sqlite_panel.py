"""SqlitePanel — High-performance SQLite database viewer for .sqlite, .sqlite3, and .db files."""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import stat
import threading
import warnings
from typing import Any, Iterator, Optional, Sequence

from PySide6.QtCore import QEvent, QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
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
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .search_bar import ViewerSearchBar
from .document_search import compile_query
from .sqlite_readonly import open_read_only
from .spreadsheet_panel import VirtualSpreadsheetModel
from atbcmder.core.theme_metrics import font_px, insets, space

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


def _open_read_only(filepath: str) -> sqlite3.Connection:
    """Open *filepath* read-only (see sqlite_readonly for the guarantees)."""
    return open_read_only(filepath).connection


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
    """Runs ``SELECT *`` and the first batch on a pool thread with its own connection."""

    def __init__(self, filepath: str, table: str, generation: int, batch: int) -> None:
        super().__init__()
        self.signals = _TableLoadSignals()
        self._filepath = filepath
        self._table = table
        self._generation = generation
        self._batch = batch

    def run(self) -> None:
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = open_read_only(self._filepath).connection
            cur = conn.cursor()
            escaped = self._table.replace('"', '""')
            cur.execute(f'SELECT * FROM "{escaped}"')
            headers = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(self._batch)
        except sqlite3.Error as exc:
            if conn is not None:
                conn.close()
            self.signals.failed.emit(self._generation, str(exc))
            return
        self.signals.loaded.emit(self._generation, _TableLoadResult(conn, cur, headers, rows))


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
    """Panel providing structured schema and data view for SQLite database files."""

    SUPPORTED_EXTENSIONS = frozenset({".sqlite", ".sqlite3", ".db"})

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS

    #: Databases larger than this query tables on a pool thread.
    ASYNC_TABLE_LOAD_SIZE: int = 8 * 1024 * 1024

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqlitePanel")

        self._conn: Optional[sqlite3.Connection] = None
        self._active_cursor: Optional[sqlite3.Cursor] = None
        self._current_table: Optional[str] = None
        self._no_data_state: bool = False
        self._all_objects: list[tuple[str, str, int, str]] = []  # (type, name, row_count, ddl)
        self._count_generation = 0
        self._count_job: Optional[_RowCountRunnable] = None
        self._snapshot_mode: bool = False
        self._table_generation: int = 0
        self._table_conn: Optional[sqlite3.Connection] = None
        self._table_jobs: dict[int, QObject] = {}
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
        """Apply theme-aware colors to error banner and secondary labels."""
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
            self.row_count_label.setStyleSheet(f"color: {secondary_fg}; font-size: {font_px('footnote')}px; background: transparent;")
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

        # Right panel: Table data + DDL schema view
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

        self.btn_toggle_ddl = QPushButton(tr("Show Schema DDL"), right_widget)
        self.btn_toggle_ddl.setCheckable(True)
        self.btn_toggle_ddl.setChecked(False)
        top_bar.addWidget(self.btn_toggle_ddl)
        right_layout.addLayout(top_bar)

        # Right vertical splitter (Table view + DDL pane)
        self.right_splitter = QSplitter(Qt.Orientation.Vertical, right_widget)
        self.right_splitter.setChildrenCollapsible(False)
        right_layout.addWidget(self.right_splitter, 1)

        # Table view
        self.table_view = QTableView(self.right_splitter)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table_view.horizontalHeader().setStretchLastSection(True)
        self.table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.right_splitter.addWidget(self.table_view)

        # DDL preview text
        self.ddl_edit = QPlainTextEdit(self.right_splitter)
        self.ddl_edit.setReadOnly(True)
        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.ddl_edit.setFont(mono_font)
        self.ddl_edit.setPlaceholderText(tr("Schema definition (DDL) will appear here."))
        self.ddl_edit.hide()
        self.right_splitter.addWidget(self.ddl_edit)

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
        self.btn_toggle_ddl.toggled.connect(self._on_toggle_ddl)
        self.search_bar.search_text_changed.connect(lambda t: self._find_text(t, forward=True))
        self.search_bar.find_next_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=True)
        )
        self.search_bar.find_prev_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=False)
        )
        self.search_bar.options_changed.connect(
            lambda *_: self._find_text(self.search_bar.search_input.text(), forward=True)
        )
        self.search_bar.closed.connect(self._on_search_closed)

        # Keyboard shortcuts
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        QShortcut(QKeySequence.StandardKey.Copy, self.table_view, self.copy_selection_to_clipboard)
        self._connect_theme_signal()

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.table_view.setFocus()

    #: Upper bound of cells scanned per search so huge result sets stay responsive.
    MAX_SEARCH_CELLS = 500_000

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Find *text* in the loaded rows, honouring the search options; wraps around."""
        model = self.table_view.model()
        if not text or not model:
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
            self.search_bar.set_match_info(0, 0)
            return

        current_idx = self.table_view.currentIndex()
        current = (current_idx.row(), current_idx.column()) if current_idx.isValid() else None
        if current is None:
            pos = 0 if forward else len(matches) - 1
        elif forward:
            pos = next((k for k, m in enumerate(matches) if m > current), 0)
        else:
            pos = next((k for k in range(len(matches) - 1, -1, -1) if matches[k] < current),
                       len(matches) - 1)
        r, c = matches[pos]
        idx = model.index(r, c)
        self.table_view.setCurrentIndex(idx)
        self.table_view.scrollTo(idx)
        self.search_bar.set_match_info(pos + 1, len(matches))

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

    def load(self, filepath: str) -> None:
        self._release_data_source()
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.table_list.clear()
        self.ddl_edit.clear()
        self._all_objects.clear()
        self._current_table = None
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
        if self._current_table == name:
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

        # A failure on the previous table must not linger over this one.
        self.error_banner.hide()
        self._no_data_state = False
        self._current_table = table_name

        obj_meta = next((m for m in self._all_objects if m[1] == table_name), None)
        obj_type = obj_meta[0] if obj_meta else "table"
        row_count = obj_meta[2] if obj_meta else -1
        ddl = obj_meta[3] if obj_meta else ""

        self.table_title_label.setText(f"{table_name} ({obj_type.upper()})")
        self._set_row_count_label(row_count)

        self.ddl_edit.setPlainText(ddl)

        self._set_model(None)
        self._close_active_cursor()
        self._table_generation += 1

        if self._load_tables_in_background():
            self._start_table_job(table_name)
            return

        try:
            cur = self._conn.cursor()
            escaped_name = table_name.replace('"', '""')
            cur.execute(f'SELECT * FROM "{escaped_name}"')
            headers = [desc[0] for desc in cur.description] if cur.description else []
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

    def _start_table_job(self, table_name: str) -> None:
        generation = self._table_generation
        job = _TableLoadRunnable(self.filepath, table_name, generation, 500)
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

    def _show_table_rows(self, cur: sqlite3.Cursor, headers: list[str], first_rows: list[tuple]) -> None:
        self._active_cursor = cur
        try:
            def row_generator() -> Iterator[list[str]]:
                try:
                    for row in first_rows:
                        yield [_format_cell_value(cell) for cell in row]
                    while True:
                        batch = cur.fetchmany(500)
                        if not batch:
                            break
                        for row in batch:
                            yield [_format_cell_value(cell) for cell in row]
                finally:
                    try:
                        cur.close()
                    except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                        _log.debug("Failed to close SQLite cursor: %s", exc)

            model = VirtualSpreadsheetModel(
                row_generator(),
                batch_size=500,
                headers=headers,
                parent=self,
            )
            self._set_model(model)

            cols = min(model.columnCount(), 50)
            for c in range(cols):
                self.table_view.resizeColumnToContents(c)
                if self.table_view.columnWidth(c) < 60:
                    self.table_view.setColumnWidth(c, 60)
                elif self.table_view.columnWidth(c) > 300:
                    self.table_view.setColumnWidth(c, 300)

        except Exception as e:
            _log.warning("Failed to show table %s: %s", self._current_table, e)
            self._show_error(safe_tr("Error loading table data: %s", str(e)))
            self._load_empty_table()

    def _load_empty_table(self) -> None:
        def empty_gen() -> Iterator[list[str]]:
            return iter([])

        model = VirtualSpreadsheetModel(empty_gen(), batch_size=50, headers=[], parent=self)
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
        self._table_generation += 1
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
        self._no_data_state = False
        self._snapshot_mode = False
        self.notice_label.hide()
        self.table_list.clear()
        self.ddl_edit.clear()
        self.filter_edit.clear()
        self.search_bar.clear_search()
        self.search_bar.hide()

    def retranslate_ui(self) -> None:
        self.left_header.setText(tr("Tables & Views"))
        self.filter_edit.setPlaceholderText(tr("Filter tables..."))
        self.ddl_edit.setPlaceholderText(tr("Schema definition (DDL) will appear here."))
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
