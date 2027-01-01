"""Read-only SQL Query Console widget for SqlitePanel."""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import QAction, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.config import Config
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, space
from .highlighter_pygments import PygmentsHighlighter
from .sqlite_editor import SqlEditor
from .sqlite_export import export_rows
from .sqlite_format import format_sql
from .sqlite_inspector import CellBlobInspectorDialog
from .sqlite_readonly import open_read_only

_log = logging.getLogger(__name__)
_INVALID_INDEX = QModelIndex()

#: Upper bound of rows materialized in the query console to guard memory.
MAX_QUERY_RESULT_ROWS = 50_000
MAX_QUERY_HISTORY = 50
MAX_FAVORITES = 50

_FAVORITES_KEY = ("viewer", "sqlite_favorite_queries")
_EXPLAIN_RE = re.compile(r"\s*EXPLAIN(\s+QUERY\s+PLAN)?\b", re.IGNORECASE)


def load_favorites() -> list[str]:
    """Pinned queries from the user configuration; damaged data reads as none."""
    try:
        # Stored as JSON text so line breaks survive the XML configuration.
        stored = json.loads(str(Config().get(*_FAVORITES_KEY, default="[]")))
    except ValueError:
        return []
    return [q for q in stored if isinstance(q, str) and q] if isinstance(stored, list) else []


def save_favorites(queries: Sequence[str]) -> None:
    config = Config()
    config.set(*_FAVORITES_KEY, json.dumps(list(queries), ensure_ascii=False))
    config.save()


def _display_cell(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, (bytes, bytearray, memoryview)):
        return f"<BLOB: {len(val)} B>"
    return str(val)


def _sort_key(val: Any) -> tuple[int, Any]:
    """Total-order sort key across NULL, numeric, text, and BLOB values."""
    if val is None:
        return (0, 0)
    if isinstance(val, (int, float)):
        return (1, float(val))
    if isinstance(val, str):
        return (2, val.casefold())
    if isinstance(val, (bytes, bytearray, memoryview)):
        return (3, bytes(val))
    return (4, str(val))


class SqlQueryResultModel(QAbstractTableModel):
    """Table model for SQL console results supporting sorting and raw value inspection."""

    def __init__(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[Any]],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._headers: list[str] = list(headers)
        self._rows: list[tuple[Any, ...]] = [tuple(r) for r in rows]

    @property
    def headers(self) -> list[str]:
        return list(self._headers)

    @property
    def raw_rows(self) -> list[tuple[Any, ...]]:
        return self._rows

    def raw_value(self, row: int, col: int) -> Any:
        if 0 <= row < len(self._rows):
            r = self._rows[row]
            if 0 <= col < len(r):
                return r[col]
        return None

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return len(self._headers)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self._headers):
            return self._headers[section]
        if orientation == Qt.Orientation.Vertical:
            return str(section + 1)
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return _display_cell(self.raw_value(index.row(), index.column()))
        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if column < 0 or column >= len(self._headers):
            return
        reverse = order == Qt.SortOrder.DescendingOrder
        self.layoutAboutToBeChanged.emit()
        self._rows.sort(
            key=lambda row: _sort_key(row[column] if column < len(row) else None),
            reverse=reverse,
        )
        self.layoutChanged.emit()


@dataclass(frozen=True)
class SqlQueryResult:
    headers: list[str]
    rows: list[tuple[Any, ...]]
    elapsed_ms: float
    truncated: bool = False


class _SqlQuerySignals(QObject):
    finished = Signal(int, object)  # (generation, SqlQueryResult)
    failed = Signal(int, str, float)  # (generation, error_message, elapsed_ms)
    cancelled = Signal(int, float)  # (generation, elapsed_ms)


class SqlQueryRunnable(QRunnable):
    """Execute a read-only SQL query in the background with safe ``conn.interrupt()`` cancellation."""

    def __init__(
        self,
        filepath: str,
        sql: str,
        generation: int,
        max_rows: int = MAX_QUERY_RESULT_ROWS,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _SqlQuerySignals()
        self._filepath = filepath
        self._sql = sql
        self._generation = generation
        self._max_rows = max_rows
        self._cancelled = False
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None

    def cancel(self) -> None:
        """Abort the query immediately by interrupting its SQLite connection."""
        with self._lock:
            self._cancelled = True
            if self._conn is not None:
                try:
                    self._conn.interrupt()
                except sqlite3.Error:
                    pass

    def run(self) -> None:
        start = time.perf_counter()
        conn: Optional[sqlite3.Connection] = None
        cur: Optional[sqlite3.Cursor] = None
        try:
            with self._lock:
                if self._cancelled:
                    self.signals.cancelled.emit(self._generation, 0.0)
                    return
                opened = open_read_only(self._filepath)
                conn = opened.connection
                self._conn = conn

            cur = conn.cursor()
            cur.execute(self._sql)
            headers = [d[0] for d in cur.description] if cur.description else []
            rows: list[tuple[Any, ...]] = []
            truncated = False
            if cur.description is not None:
                remaining = self._max_rows + 1
                while remaining > 0:
                    if self._cancelled:
                        elapsed_ms = (time.perf_counter() - start) * 1000.0
                        self.signals.cancelled.emit(self._generation, elapsed_ms)
                        return
                    chunk = cur.fetchmany(min(1000, remaining))
                    if not chunk:
                        break
                    rows.extend(chunk)
                    remaining -= len(chunk)
                if len(rows) > self._max_rows:
                    rows = rows[: self._max_rows]
                    truncated = True

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            if self._cancelled:
                self.signals.cancelled.emit(self._generation, elapsed_ms)
                return
            self.signals.finished.emit(
                self._generation,
                SqlQueryResult(headers=headers, rows=rows, elapsed_ms=elapsed_ms, truncated=truncated),
            )
        except sqlite3.OperationalError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            if self._cancelled or "interrupted" in str(exc).lower():
                self.signals.cancelled.emit(self._generation, elapsed_ms)
            else:
                self.signals.failed.emit(self._generation, str(exc), elapsed_ms)
        except sqlite3.Error as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self.signals.failed.emit(self._generation, str(exc), elapsed_ms)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self.signals.failed.emit(self._generation, str(exc), elapsed_ms)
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


def _query_preview(query: str) -> str:
    preview = " ".join(query.split())
    return preview[:61] + "…" if len(preview) > 64 else preview


class SqlQueryConsoleWidget(QWidget):
    """Sandboxed read-only SQL query editor, runner, history selector, and result viewer."""

    #: (headers, raw row values, column) of the current result cell
    cell_selected = Signal(object, object, int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqlQueryConsoleWidget")
        self._filepath: str = ""
        self._generation: int = 0
        self._active_job: Optional[SqlQueryRunnable] = None
        self._active_signals: dict[int, QObject] = {}
        self._history: list[str] = []
        self._favorites: list[str] = load_favorites()
        self._last_result: Optional[SqlQueryResult] = None
        self._last_error: str = ""
        self._was_cancelled: bool = False

        self._setup_ui()
        self._connect_signals()
        self.retranslate_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xs"))

        # Controls bar
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(space("sm"))

        self.btn_run = QPushButton(self)
        self.btn_run.setObjectName("SqlRunButton")
        controls.addWidget(self.btn_run)

        self.btn_cancel = QPushButton(self)
        self.btn_cancel.setObjectName("SqlCancelButton")
        self.btn_cancel.setEnabled(False)
        controls.addWidget(self.btn_cancel)

        self.btn_explain = QPushButton(self)
        self.btn_explain.setObjectName("SqlExplainButton")
        controls.addWidget(self.btn_explain)

        self.btn_format = QPushButton(self)
        self.btn_format.setObjectName("SqlFormatButton")
        controls.addWidget(self.btn_format)

        self.history_combo = QComboBox(self)
        self.history_combo.setObjectName("SqlHistoryCombo")
        self.history_combo.setMinimumWidth(120)
        self.history_combo.setMaximumWidth(320)
        controls.addWidget(self.history_combo)

        self.btn_favorites = QPushButton(self)
        self.btn_favorites.setObjectName("SqlFavoritesButton")
        self.favorites_menu = QMenu(self.btn_favorites)
        self.favorites_menu.aboutToShow.connect(self._rebuild_favorites_menu)
        self.btn_favorites.setMenu(self.favorites_menu)
        controls.addWidget(self.btn_favorites)

        self.btn_export = QPushButton(self)
        self.btn_export.setObjectName("SqlExportButton")
        self.btn_export.setEnabled(False)
        self.export_menu = QMenu(self.btn_export)
        self.action_export_csv = QAction(self.export_menu)
        self.action_export_json = QAction(self.export_menu)
        self.action_export_sql = QAction(self.export_menu)
        self.export_menu.addAction(self.action_export_csv)
        self.export_menu.addAction(self.action_export_json)
        self.export_menu.addAction(self.action_export_sql)
        self.action_export_md = QAction(self.export_menu)
        self.export_menu.addAction(self.action_export_md)
        self.btn_export.setMenu(self.export_menu)
        controls.addWidget(self.btn_export)

        controls.addStretch(1)

        self.status_label = QLabel(self)
        self.status_label.setObjectName("SqlStatusLabel")
        self.status_label.setStyleSheet(f"font-size: {font_px('footnote')}px;")
        controls.addWidget(self.status_label)
        layout.addLayout(controls)

        # Vertical splitter: SQL editor on top, result table on bottom
        self.splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter, 1)

        # SQL editor with completion, based on CodeViewerWidget + PygmentsHighlighter
        self.editor = SqlEditor(self.splitter)
        self.editor.setObjectName("SqlQueryEditor")
        self.editor.setReadOnly(False)
        self.editor.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.editor._auto_copy = False
        self.highlighter = PygmentsHighlighter(self.editor.document())
        self.highlighter.set_theme(ThemeManager.instance().is_dark())
        self.highlighter.set_language("sql")
        self.splitter.addWidget(self.editor)

        # Results view
        self.result_view = QTableView(self.splitter)
        self.result_view.setObjectName("SqlResultTableView")
        self.result_view.setAlternatingRowColors(True)
        self.result_view.setSortingEnabled(True)
        self.result_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.result_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.result_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.result_view.horizontalHeader().setStretchLastSection(True)
        self.result_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.splitter.addWidget(self.result_view)
        self.splitter.setSizes([160, 340])

    def _connect_signals(self) -> None:
        self.btn_run.clicked.connect(self.execute_current_query)
        self.btn_cancel.clicked.connect(self.cancel_query)
        self.btn_explain.clicked.connect(self.explain_current_query)
        self.btn_format.clicked.connect(self.format_current_sql)
        self.history_combo.activated.connect(self._on_history_selected)
        self.action_export_csv.triggered.connect(lambda: self._export_results("csv"))
        self.action_export_json.triggered.connect(lambda: self._export_results("json"))
        self.action_export_sql.triggered.connect(lambda: self._export_results("sql"))
        self.action_export_md.triggered.connect(lambda: self._export_results("md"))
        self.result_view.doubleClicked.connect(self._inspect_cell_at_index)
        self.result_view.customContextMenuRequested.connect(self._show_result_context_menu)

        run_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.editor)
        run_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        run_shortcut.activated.connect(self.execute_current_query)

        run_enter_shortcut = QShortcut(QKeySequence("Ctrl+Enter"), self.editor)
        run_enter_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        run_enter_shortcut.activated.connect(self.execute_current_query)

    @property
    def is_running(self) -> bool:
        return self._active_job is not None

    @property
    def query_history(self) -> list[str]:
        return list(self._history)

    @property
    def last_result(self) -> Optional[SqlQueryResult]:
        return self._last_result

    def set_database(self, filepath: str) -> None:
        """Bind the console to *filepath*, cancelling any previous running query."""
        self.cancel_query()
        self._filepath = filepath
        self._last_result = None
        self._last_error = ""
        self._was_cancelled = False
        self._set_result_model(None)
        self.btn_export.setEnabled(False)
        self.status_label.setText(tr("Read-only SQL sandbox ready"))

    def set_query(self, sql: str) -> None:
        self.editor.setPlainText(sql)

    # -- formatting, query plan, favorites -----------------------------

    def format_current_sql(self) -> None:
        """Format the editor text as one undoable change."""
        source = self.editor.toPlainText()
        formatted = format_sql(source)
        if formatted == source:
            return
        cursor = QTextCursor(self.editor.document())
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(formatted)

    def explain_current_query(self) -> None:
        """Show SQLite's query plan for the selected or whole SQL text."""
        sql = _EXPLAIN_RE.sub("", self._current_sql(), count=1).strip()
        if sql:
            self.execute_query(f"EXPLAIN QUERY PLAN {sql}", record=False)

    @property
    def favorites(self) -> list[str]:
        return list(self._favorites)

    def toggle_favorite(self, sql: str) -> bool:
        """Pin or unpin *sql*; returns whether it is pinned now."""
        query = sql.strip()
        if not query:
            return False
        # Another viewer window may have changed the stored list.
        favorites = load_favorites()
        pinned = query not in favorites
        if pinned:
            favorites = [query, *favorites][:MAX_FAVORITES]
        else:
            favorites.remove(query)
        try:
            save_favorites(favorites)
        except OSError as exc:
            _log.warning("Could not save favorite queries: %s", exc)
            self.status_label.setText(safe_tr("Could not save favorites: %s", exc))
        self._favorites = favorites
        return pinned

    def _rebuild_favorites_menu(self) -> None:
        self._favorites = load_favorites()
        menu = self.favorites_menu
        menu.clear()
        current = self._current_sql()
        pin = menu.addAction(
            tr("Unpin Current Query") if current in self._favorites else tr("Pin Current Query"))
        pin.setEnabled(bool(current))
        pin.triggered.connect(lambda: self.toggle_favorite(current))
        menu.addSeparator()
        if not self._favorites:
            menu.addAction(tr("No favorites yet")).setEnabled(False)
        for query in self._favorites:
            action = menu.addAction(_query_preview(query).replace("&", "&&"))
            action.setToolTip(query)
            action.triggered.connect(lambda _checked=False, q=query: self._load_favorite(q))

    def _load_favorite(self, query: str) -> None:
        self.set_query(query)
        self.editor.setFocus()

    def apply_theme(self, dark: bool) -> None:
        self.highlighter.set_theme(dark)

    def _record_history(self, sql: str) -> None:
        normalized = sql.strip()
        if not normalized:
            return
        if normalized in self._history:
            self._history.remove(normalized)
        self._history.insert(0, normalized)
        if len(self._history) > MAX_QUERY_HISTORY:
            self._history = self._history[:MAX_QUERY_HISTORY]
        self._refresh_history_combo()

    def _refresh_history_combo(self) -> None:
        self.history_combo.blockSignals(True)
        try:
            self.history_combo.clear()
            self.history_combo.addItem(tr("Query History…"), "")
            for query in self._history:
                self.history_combo.addItem(_query_preview(query), query)
            self.history_combo.setCurrentIndex(0)
        finally:
            self.history_combo.blockSignals(False)

    def _on_history_selected(self, index: int) -> None:
        if index <= 0:
            return
        sql = self.history_combo.itemData(index)
        if isinstance(sql, str) and sql:
            self.editor.setPlainText(sql)
            self.editor.setFocus()
        self.history_combo.setCurrentIndex(0)

    def execute_current_query(self) -> None:
        """Run the current SQL text (or selected text) on a background read-only connection."""
        self.execute_query(self._current_sql())

    def _current_sql(self) -> str:
        cursor = self.editor.textCursor()
        sql = cursor.selectedText().replace("\u2029", "\n").strip() if cursor.hasSelection() else ""
        return sql or self.editor.toPlainText().strip()

    def execute_query(self, sql: str, *, record: bool = True) -> None:
        """Execute *sql* asynchronously in the read-only sandbox."""
        query = (sql or "").strip()
        if not query or not self._filepath:
            return

        self.cancel_query()
        if record:
            self._record_history(query)
        self._last_error = ""
        self._was_cancelled = False

        self._generation += 1
        gen = self._generation
        job = SqlQueryRunnable(self._filepath, query, gen)
        self._active_job = job
        self._active_signals[gen] = job.signals
        job.signals.finished.connect(self._on_query_finished, Qt.ConnectionType.QueuedConnection)
        job.signals.failed.connect(self._on_query_failed, Qt.ConnectionType.QueuedConnection)
        job.signals.cancelled.connect(self._on_query_cancelled, Qt.ConnectionType.QueuedConnection)

        self.btn_run.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.status_label.setText(tr("Running query…"))
        QThreadPool.globalInstance().start(job)

    def cancel_query(self) -> None:
        """Cancel any in-flight SQL query via ``conn.interrupt()``."""
        self._generation += 1
        job = self._active_job
        self._active_job = None
        if job is not None:
            job.cancel()
            self._was_cancelled = True
            self.status_label.setText(tr("Query cancelled"))
        self.btn_run.setEnabled(True)
        self.btn_cancel.setEnabled(False)

    def _on_query_finished(self, generation: int, result: object) -> None:
        self._active_signals.pop(generation, None)
        if generation != self._generation or not isinstance(result, SqlQueryResult):
            return
        self._active_job = None
        self._last_result = result
        self.btn_run.setEnabled(True)
        self.btn_cancel.setEnabled(False)

        model = SqlQueryResultModel(result.headers, result.rows, parent=self)
        self._set_result_model(model)
        self.btn_export.setEnabled(bool(result.headers))

        cols = min(model.columnCount(), 50)
        for c in range(cols):
            self.result_view.resizeColumnToContents(c)
            if self.result_view.columnWidth(c) > 300:
                self.result_view.setColumnWidth(c, 300)

        self._update_status_text()

    def _on_query_failed(self, generation: int, message: str, elapsed_ms: float) -> None:
        self._active_signals.pop(generation, None)
        if generation != self._generation:
            return
        self._active_job = None
        self._last_error = message
        self.btn_run.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.status_label.setText(safe_tr("Error (%.1f ms): %s", elapsed_ms, message))

    def _on_query_cancelled(self, generation: int, elapsed_ms: float) -> None:
        self._active_signals.pop(generation, None)
        if generation != self._generation:
            return
        self._active_job = None
        self._was_cancelled = True
        self.btn_run.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.status_label.setText(safe_tr("Cancelled (%.1f ms)", elapsed_ms))

    def _update_status_text(self) -> None:
        if self._last_result is None:
            return
        res = self._last_result
        if res.truncated:
            self.status_label.setText(
                safe_tr("%d+ rows (truncated) in %.1f ms", len(res.rows), res.elapsed_ms)
            )
        else:
            self.status_label.setText(
                safe_tr("%d rows in %.1f ms", len(res.rows), res.elapsed_ms)
            )

    def _set_result_model(self, model: Optional[SqlQueryResultModel]) -> None:
        old_model = self.result_view.model()
        old_selection = self.result_view.selectionModel()
        self.result_view.setModel(model)
        if old_selection is not None and old_selection.parent() is self.result_view:
            old_selection.deleteLater()
        if isinstance(old_model, SqlQueryResultModel) and old_model.parent() is self:
            old_model.deleteLater()
        if model is not None:
            self.result_view.selectionModel().currentChanged.connect(self._on_current_changed)

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        model = self.result_view.model()
        if current.isValid() and isinstance(model, SqlQueryResultModel):
            self.cell_selected.emit(model.headers, list(model.raw_rows[current.row()]), current.column())

    def _inspect_cell_at_index(self, index: QModelIndex) -> None:
        model = self.result_view.model()
        if not index.isValid() or not isinstance(model, SqlQueryResultModel):
            return
        col_name = model.headers[index.column()] if index.column() < len(model.headers) else ""
        raw_val = model.raw_value(index.row(), index.column())
        dlg = CellBlobInspectorDialog(col_name, raw_val, self)
        dlg.exec()

    def _show_result_context_menu(self, pos) -> None:
        index = self.result_view.indexAt(pos)
        menu = QMenu(self)
        if index.isValid():
            act_inspect = QAction(tr("Inspect Cell / BLOB…"), menu)
            act_inspect.triggered.connect(lambda: self._inspect_cell_at_index(index))
            menu.addAction(act_inspect)

            val = str(self.result_view.model().data(index, Qt.ItemDataRole.DisplayRole) or "")
            act_copy = QAction(tr("Copy Cell Value"), menu)
            act_copy.triggered.connect(lambda: self._copy_text(val))
            menu.addAction(act_copy)
        if menu.actions():
            menu.exec(self.result_view.viewport().mapToGlobal(pos))

    def _copy_text(self, text: str) -> None:
        cb = QApplication.clipboard()
        if cb and text:
            cb.setText(text)

    def export_results_to_path(self, fmt: str, filepath: str) -> int:
        """Export current query result set to *filepath* in format ``csv``, ``json``, ``sql``, or ``md``."""
        model = self.result_view.model()
        if not isinstance(model, SqlQueryResultModel):
            return 0
        return export_rows(fmt, filepath, "query_result", model.headers, model.raw_rows)

    def _export_results(self, fmt: str) -> None:
        model = self.result_view.model()
        if not isinstance(model, SqlQueryResultModel):
            return
        filters = {
            "csv": (tr("Export Query Results as CSV"), "query_result.csv", tr("CSV Files (*.csv);;All Files (*)")),
            "json": (tr("Export Query Results as JSON"), "query_result.json", tr("JSON Files (*.json);;All Files (*)")),
            "sql": (tr("Export Query Results as SQL"), "query_result.sql", tr("SQL Files (*.sql);;All Files (*)")),
            "md": (
                tr("Export Query Results as Markdown"), "query_result.md",
                tr("Markdown Files (*.md);;All Files (*)")),
        }
        title, default_name, file_filter = filters[fmt]
        path, _ = QFileDialog.getSaveFileName(self, title, default_name, file_filter)
        if not path:
            return
        try:
            count = self.export_results_to_path(fmt, path)
            self.status_label.setText(safe_tr("Exported %d rows", count))
        except OSError as exc:
            self.status_label.setText(safe_tr("Export failed: %s", str(exc)))

    def cleanup(self) -> None:
        self.cancel_query()
        self._filepath = ""
        self._last_result = None
        self._set_result_model(None)
        self.btn_export.setEnabled(False)

    def retranslate_ui(self) -> None:
        self.btn_run.setText(tr("Run Query"))
        self.btn_run.setToolTip(tr("Execute read-only SQL query (⌘↩ / Ctrl+Enter)"))
        self.btn_cancel.setText(tr("Cancel"))
        self.btn_cancel.setToolTip(tr("Interrupt running query"))
        self.btn_explain.setText(tr("Explain"))
        self.btn_explain.setToolTip(tr("Show how SQLite would run this query (EXPLAIN QUERY PLAN)"))
        self.btn_format.setText(tr("Format SQL"))
        self.btn_favorites.setText(tr("Favorites"))
        self.btn_export.setText(tr("Export…"))
        self.action_export_csv.setText(tr("Export as CSV…"))
        self.action_export_json.setText(tr("Export as JSON…"))
        self.action_export_sql.setText(tr("Export as SQL (INSERT)…"))
        self.action_export_md.setText(tr("Export as Markdown…"))
        self.editor.setPlaceholderText(tr("Enter read-only SELECT / PRAGMA SQL query…"))
        self._refresh_history_combo()
        if self._last_result is not None:
            self._update_status_text()
        elif not self.is_running and not self._last_error and not self._was_cancelled:
            self.status_label.setText(tr("Read-only SQL sandbox ready"))
