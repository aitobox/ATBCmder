"""SqlitePanel — SQLite explorer for .sqlite, .sqlite3, and .db files.

Browsing is strictly read-only.  In the standalone viewer, cell editing can be unlocked per
table: edits are staged in the grid model and written in one short transaction on Save.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import stat
import warnings
import weakref
from collections import deque
from contextlib import closing, suppress
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Optional, Sequence

from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .document_search import compile_query
from .email_helpers import format_size
from .job_bar import JobBar
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ViewerSearchBar
from .sheet_model import VirtualSpreadsheetModel
from .sqlite_column_stats import ColumnStatsRunnable
from .sqlite_export import build_table_select_sql, export_rows, export_selected_rows, stream_table_rows
from .sqlite_filter_bar import SqliteFilterBar
from .sqlite_global_search import GlobalDbSearchWidget
from .sqlite_inspector import (
    CellBlobInspectorDialog,
    ForeignKeyInfo,
    SchemaExplorerWidget,
    TableSchema,
    load_table_schema,
)
from .sqlite_inspector_drawer import TAB_CELL, RowCellInspectorDrawer
from .sqlite_jobs import JobSlot
from .sqlite_model import ForeignKeyRole, SqliteCellDelegate, SqliteTableModel
from .sqlite_model import format_cell_value as _format_cell_value
from .sqlite_object_tree import (
    KIND_COLUMN,
    KIND_INDEX,
    KIND_OVERVIEW,
    KIND_TABLE,
    KIND_TRIGGER,
    SqliteObjectTree,
    TreeObject,
)
from .sqlite_overview import DatabaseOverviewWidget
from .sqlite_pending_bar import (
    PendingChangesBar,
    SqlPreviewDialog,
    UnsavedChoice,
    ask_unsaved_changes,
    confirm_export_without_changes,
)
from .sqlite_query_builder import (
    FilterCondition,
    FilterOp,
    RowLocator,
    SortSpec,
    build_order_by,
    conditions_to_where_sql,
    format_sql_literal,
    resolve_row_locator,
    validate_where,
)
from .sqlite_query_console import SqlQueryConsoleWidget
from .sqlite_readonly import (
    ColumnMeta,
    load_column_meta,
    load_database_info,
    open_read_only,
    quote_sqlite_identifier,
)
from .sqlite_table_jobs import (
    ROW_COUNT_PENDING,
    ROW_COUNT_UNKNOWN,
    FilteredCountJob,
    TableQuery,
    _RowCountRunnable,
    _TableLoadResult,
    _TableLoadRunnable,
    _TableSearchResult,
    _TableSearchRunnable,
)
from .sqlite_writer import (
    EditEligibility,
    RowKey,
    SqliteEditError,
    StagedCellEdit,
    check_edit_eligibility,
    commit_staged_edits,
    generate_update_sql,
)

_log = logging.getLogger(__name__)

#: Debounce interval for full-table background LIKE search.
SEARCH_DEBOUNCE_MS = 180
#: Steps remembered by the Back button.
MAX_HISTORY = 20
#: Larger selections show only their cell count.
MAX_SUMMARY_CELLS = 200_000
#: Rows fetched at most to bring a remembered cell back into view.
MAX_FOCUS_ROWS = 20_000

TAB_DATA, TAB_SCHEMA, TAB_CONSOLE, TAB_SEARCH = range(4)

#: Panels with an open database; a save pauses the readers of every panel on the same file.
_open_panels: weakref.WeakSet[SqlitePanel] = weakref.WeakSet()


@dataclass(frozen=True)
class _Location:
    """A place the Back button returns to."""

    table: str
    conditions: tuple[FilterCondition, ...]
    raw_where: str
    sorts: tuple[SortSpec, ...]
    cell: Optional[tuple[int, str]]


@dataclass(frozen=True)
class _Suspended:
    """What to restore after the readers were released for a write."""

    cell: Optional[tuple[int, str]]
    staged: list[StagedCellEdit]
    had_rows: bool


class SqlitePanel(BaseViewerPanel):
    """Structured schema, data grid with filters and guarded edits, SQL console, and global search."""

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
        #: Rough row counts of large tables that are not counted yet.
        self._estimates: dict[str, int] = {}
        self._export_job = PanelJobSlot(self)
        self._snapshot_mode: bool = False
        self._table_generation: int = 0
        self._table_conn: Optional[sqlite3.Connection] = None
        self._table_job: Optional[_TableLoadRunnable] = None
        self._table_jobs: dict[int, QObject] = {}

        # Current table: identity of its rows, columns, references, and sort order
        self._locator: Optional[RowLocator] = None
        self._columns: list[ColumnMeta] = []
        self._foreign_keys: dict[str, list[ForeignKeyInfo]] = {}
        self._sorts: list[SortSpec] = []
        self._filtered_count: Optional[int] = None
        self._count_slot = JobSlot(self)
        self._count_slot.result.connect(self._on_filtered_count)
        self._count_slot.failed.connect(lambda message: _log.debug("Filtered count failed: %s", message))
        #: Cell to select once rows arrive: (row, column name).
        self._pending_cell: Optional[tuple[int, str]] = None
        self._history: deque[_Location] = deque(maxlen=MAX_HISTORY)

        # Editing
        self._compact: bool = False
        self._edit_unlocked: bool = False
        self._eligibility = EditEligibility()
        #: Edits kept while the grid reloads after a failed or foreign save.
        self._pending_staged: list[StagedCellEdit] = []

        # Full-table background LIKE search state
        self._search_generation: int = 0
        self._search_job: Optional[_TableSearchRunnable] = None
        self._search_signals: dict[int, QObject] = {}
        self._search_matches: list[tuple[int, int]] = []
        self._search_match_pos: int = -1
        self._active_search_query: str = ""
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DEBOUNCE_MS)

        # Selection changes arrive in bursts; the drawer and summary follow once per burst.
        self._selection_timer = QTimer(self)
        self._selection_timer.setSingleShot(True)
        self._selection_timer.setInterval(0)

        self._updating_theme: bool = False
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()
        self.retranslate_ui()

    @property
    def is_loading(self) -> bool:
        return self._table_generation in self._table_jobs

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self) -> None:
        """Apply theme tokens to banners, secondary labels, and child widgets."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            tokens = ThemeManager.instance().tokens()
            dark = self._is_dark_theme()
            self.error_banner.setStyleSheet(
                f"QFrame#SqliteErrorBanner {{ background: {tokens.surface};"
                f" border-bottom: 2px solid {tokens.danger}; }}"
            )
            self.error_label.setStyleSheet(f"color: {tokens.danger}; font-weight: 500; background: transparent;")
            self.notice_label.setStyleSheet(
                f"QLabel#SqliteNotice {{ background: {tokens.marked}; color: {tokens.marked_text}; }}")
            self.left_header.setStyleSheet(f"font-weight: 600; color: {tokens.secondary}; background: transparent;")
            secondary = f"color: {tokens.secondary}; font-size: {font_px('footnote')}px; background: transparent;"
            for label in (self.summary_label, self.breadcrumb_label, self.row_count_label, self.selection_label):
                label.setStyleSheet(secondary)
            self.schema_explorer.apply_theme(dark)
            self.sql_console.apply_theme(dark)
            self.inspector_drawer.apply_theme(dark)
            for widget in (self.filter_bar, self.pending_bar, self.overview, self.global_search):
                widget.apply_theme()
            self.table_view.viewport().update()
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

        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("SqliteErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        main_layout.addWidget(self.error_banner)

        # Read-only snapshot notice (kept apart from transient errors)
        self.notice_label = QLabel(self)
        self.notice_label.setObjectName("SqliteNotice")
        self.notice_label.setWordWrap(True)
        self.notice_label.setContentsMargins(*insets("lg", "xs"))
        self.notice_label.hide()
        main_layout.addWidget(self.notice_label)

        main_layout.addLayout(self._build_context_bar())

        # Object tree | overview or table workspace | inspector drawer
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        main_layout.addWidget(self.splitter, 1)
        self.splitter.addWidget(self._build_object_pane())
        self.page_stack = QStackedWidget(self.splitter)
        self.page_stack.addWidget(self._build_workspace())
        self.overview = DatabaseOverviewWidget(self.page_stack)
        self.page_stack.addWidget(self.overview)
        self.splitter.addWidget(self.page_stack)
        self.inspector_drawer = RowCellInspectorDrawer(self.splitter)
        self.inspector_drawer.stats_job_factory = self._stats_job
        self.inspector_drawer.setMinimumWidth(330)
        self.inspector_drawer.hide()
        self.splitter.addWidget(self.inspector_drawer)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([220, 680, 320])

        self.pending_bar = PendingChangesBar(self)
        main_layout.addWidget(self.pending_bar)
        self.job_bar = JobBar(self)
        self.job_bar.cancelled.connect(self._export_job.cancel)
        main_layout.addWidget(self.job_bar)

        status = QHBoxLayout()
        status.setContentsMargins(*insets("md", "xs"))
        self.row_count_label = QLabel("", self)
        self.selection_label = QLabel("", self)
        status.addWidget(self.row_count_label)
        status.addStretch(1)
        status.addWidget(self.selection_label)
        main_layout.addLayout(status)

        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        main_layout.addWidget(self.search_bar)
        self._apply_theme()

    def _build_context_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setContentsMargins(*insets("md", "sm", "md", "none"))
        bar.setSpacing(space("sm"))
        self.summary_label = QLabel(self)
        self.summary_label.setObjectName("SqliteSummaryBadge")
        bar.addWidget(self.summary_label)
        bar.addStretch(1)

        self.btn_global_search = QPushButton(self)
        self.btn_global_search.setObjectName("SqliteGlobalSearchButton")
        bar.addWidget(self.btn_global_search)

        self.btn_export = QPushButton(self)
        self.btn_export.setObjectName("SqliteExportButton")
        self.export_menu = QMenu(self.btn_export)
        self.export_selected_menu = QMenu(self.export_menu)
        self.action_export_csv, self.action_export_json, self.action_export_sql, self.action_export_md = (
            self._add_export_action(self.export_menu, fmt, selected=False) for fmt in ("csv", "json", "sql", "md"))
        self.export_menu.addSeparator()
        self.export_menu.addMenu(self.export_selected_menu)
        self._selected_export_actions = [
            self._add_export_action(self.export_selected_menu, fmt, selected=True)
            for fmt in ("csv", "json", "sql", "md")
        ]
        self.btn_export.setMenu(self.export_menu)
        bar.addWidget(self.btn_export)

        self.btn_inspector = QPushButton(self)
        self.btn_inspector.setObjectName("SqliteInspectorButton")
        self.btn_inspector.setCheckable(True)
        bar.addWidget(self.btn_inspector)

        self.btn_edit = QPushButton(self)
        self.btn_edit.setObjectName("SqliteEditButton")
        self.btn_edit.setCheckable(True)
        self.btn_edit.setEnabled(False)
        bar.addWidget(self.btn_edit)
        return bar

    def _add_export_action(self, menu: QMenu, fmt: str, *, selected: bool) -> QAction:
        action = QAction(menu)
        action.triggered.connect(lambda: self._export_table_dialog(fmt, selected=selected))
        menu.addAction(action)
        return action

    def _build_object_pane(self) -> QWidget:
        pane = QWidget(self.splitter)
        pane.setMinimumWidth(190)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(*insets("md", "md", "xs", "md"))
        layout.setSpacing(space("sm"))
        self.left_header = QLabel(pane)
        layout.addWidget(self.left_header)
        self.filter_edit = QLineEdit(pane)
        self.filter_edit.setClearButtonEnabled(True)
        layout.addWidget(self.filter_edit)
        self.object_tree = SqliteObjectTree(pane)
        self.object_tree.schema_loader = self._load_schema
        layout.addWidget(self.object_tree, 1)
        return pane

    def _build_workspace(self) -> QWidget:
        workspace = QWidget(self.page_stack)
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(*insets("xs", "md", "md", "none"))
        layout.setSpacing(space("sm"))

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        self.btn_back = QPushButton(workspace)
        self.btn_back.hide()
        top_bar.addWidget(self.btn_back)
        self.table_title_label = QLabel(workspace)
        self.table_title_label.setStyleSheet(f"font-size: {font_px('callout')}px; font-weight: 600;")
        top_bar.addWidget(self.table_title_label)
        self.breadcrumb_label = QLabel(workspace)
        self.breadcrumb_label.hide()
        top_bar.addWidget(self.breadcrumb_label)
        top_bar.addStretch(1)
        self.btn_toggle_ddl = QPushButton(workspace)
        self.btn_toggle_ddl.setCheckable(True)
        top_bar.addWidget(self.btn_toggle_ddl)
        layout.addLayout(top_bar)

        # Data | Schema | SQL Console | Global Search
        self.view_tabs = QTabWidget(workspace)
        self.view_tabs.setObjectName("SqliteViewTabs")
        layout.addWidget(self.view_tabs, 1)

        data_page = QWidget(self.view_tabs)
        data_layout = QVBoxLayout(data_page)
        data_layout.setContentsMargins(0, 0, 0, 0)
        data_layout.setSpacing(space("sm"))
        self.filter_bar = SqliteFilterBar(data_page)
        self.filter_bar.validator = self._validate_where
        self.filter_bar.change_guard = self._guard_staged
        data_layout.addWidget(self.filter_bar)

        self.right_splitter = QSplitter(Qt.Orientation.Vertical, data_page)
        self.right_splitter.setChildrenCollapsible(False)
        data_layout.addWidget(self.right_splitter, 1)
        self.table_view = QTableView(self.right_splitter)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectItems)
        self.table_view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table_view.setMouseTracking(True)  # foreign-key link hover
        self.cell_delegate = SqliteCellDelegate(self.table_view)
        self.table_view.setItemDelegate(self.cell_delegate)
        header = self.table_view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        header.setSectionsClickable(True)
        header.setResizeContentsPrecision(50)  # rows measured per column on every load
        self.table_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.right_splitter.addWidget(self.table_view)

        self.ddl_edit = QPlainTextEdit(self.right_splitter)
        self.ddl_edit.setReadOnly(True)
        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.ddl_edit.setFont(mono_font)
        self.ddl_edit.hide()
        self.right_splitter.addWidget(self.ddl_edit)
        self.view_tabs.addTab(data_page, "")

        self.schema_explorer = SchemaExplorerWidget(self.view_tabs)
        self.view_tabs.addTab(self.schema_explorer, "")
        self.sql_console = SqlQueryConsoleWidget(self.view_tabs)
        self.view_tabs.addTab(self.sql_console, "")
        self.global_search = GlobalDbSearchWidget(self.view_tabs)
        self.view_tabs.addTab(self.global_search, "")
        return workspace

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._on_name_filter_changed)
        self.object_tree.object_selected.connect(self._on_object_selected)
        self.object_tree.customContextMenuRequested.connect(self._show_table_context_menu)
        self.table_view.customContextMenuRequested.connect(self._show_cell_context_menu)
        self.table_view.clicked.connect(self._on_cell_clicked)
        self.table_view.doubleClicked.connect(self._on_cell_double_clicked)
        self.table_view.horizontalHeader().sectionClicked.connect(self._on_header_clicked)
        self.btn_toggle_ddl.toggled.connect(self._on_toggle_ddl)
        self.btn_global_search.clicked.connect(self.show_global_search)
        self.btn_inspector.toggled.connect(self._on_inspector_toggled)
        self.page_stack.currentChanged.connect(
            lambda _page: self._on_inspector_toggled(self.btn_inspector.isChecked()))
        self.btn_edit.toggled.connect(self._on_edit_toggled)
        self.btn_back.clicked.connect(self.go_back)
        self.export_menu.aboutToShow.connect(
            lambda: self.export_selected_menu.setEnabled(bool(self._selected_rows())))

        self.filter_bar.filters_changed.connect(self._on_filters_changed)
        self.filter_bar.hidden_columns_changed.connect(self._apply_hidden_columns)
        self.filter_bar.open_in_sql_requested.connect(self._open_filter_in_console)
        self.schema_explorer.table_requested.connect(self.select_table)
        self.overview.table_requested.connect(self.select_table)
        self.sql_console.cell_selected.connect(self.inspector_drawer.show_result_cell)
        self.global_search.result_activated.connect(self._open_search_result)
        self.view_tabs.currentChanged.connect(lambda _index: self._selection_timer.start())

        drawer = self.inspector_drawer
        drawer.edit_requested.connect(self._on_drawer_edit)
        drawer.fk_requested.connect(self.follow_foreign_key)
        drawer.filter_requested.connect(self._add_filter)
        drawer.pop_out_requested.connect(self._pop_out_value)
        self.pending_bar.preview_requested.connect(self.preview_changes)
        self.pending_bar.undo_requested.connect(self.undo_change)
        self.pending_bar.discard_requested.connect(self.discard_changes)
        self.pending_bar.save_requested.connect(self.save_changes)

        self._selection_timer.timeout.connect(self._sync_selection)
        self._search_timer.timeout.connect(self._execute_table_search)
        self.search_bar.search_text_changed.connect(self._on_search_text_changed)
        self.search_bar.find_next_requested.connect(self._on_find_next)
        self.search_bar.find_prev_requested.connect(self._on_find_prev)
        self.search_bar.options_changed.connect(lambda *_: self._schedule_table_search(immediate=True))
        self.search_bar.closed.connect(self._on_search_closed)

        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        QShortcut(QKeySequence("Ctrl+Shift+F"), self, self.show_global_search)
        QShortcut(QKeySequence.StandardKey.Copy, self.table_view, self.copy_selection_to_clipboard)
        for key, slot in (
            (QKeySequence.StandardKey.Save, self.save_changes),
            (QKeySequence.StandardKey.Undo, self.undo_change),
        ):
            shortcut = QShortcut(key, self.table_view)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(slot)
        self._connect_theme_signal()

    # ------------------------------------------------------------------
    # Host contract
    # ------------------------------------------------------------------

    def set_compact_mode(self, compact: bool) -> None:
        """Quick View layout: browsing only, with the inspector closed."""
        self._compact = compact
        self.btn_edit.setVisible(not compact)
        if compact:
            self.btn_inspector.setChecked(False)
        self._refresh_eligibility()

    def confirm_close(self) -> bool:
        """Offer to save staged edits; False when the panel must stay."""
        return self._guard_staged()

    def view_state(self) -> object:
        return {
            "inspector": self.btn_inspector.isChecked(),
            "inspector_tab": self.inspector_drawer.tabs.currentIndex(),
            "splitter": self.splitter.sizes() if self.btn_inspector.isChecked() else None,
        }

    def restore_view_state(self, state: object) -> None:
        if not isinstance(state, dict):
            return
        self.inspector_drawer.tabs.setCurrentIndex(int(state.get("inspector_tab") or 0))
        self.btn_inspector.setChecked(bool(state.get("inspector")) and not self._compact)
        sizes = state.get("splitter")
        if sizes:
            self.splitter.setSizes(sizes)

    # ------------------------------------------------------------------
    # Staged edits
    # ------------------------------------------------------------------

    def _model(self) -> Optional[SqliteTableModel]:
        model = self.table_view.model()
        return model if isinstance(model, SqliteTableModel) else None

    def staged_edits(self) -> list[StagedCellEdit]:
        model = self._model()
        return [*(model.staged_edits if model is not None else ()), *self._pending_staged]

    def _guard_staged(self) -> bool:
        """Resolve staged edits before something replaces the grid; False means stay."""
        self.cell_delegate.commit_open_editor()
        edits = self.staged_edits()
        if not edits:
            return True
        choice = ask_unsaved_changes(self, self._current_table or "", len(edits))
        if choice is UnsavedChoice.SAVE:
            return self.save_changes()
        if choice is UnsavedChoice.DISCARD:
            self.discard_changes()
            return True
        return False

    def _refresh_eligibility(self) -> None:
        kind = self._object_type(self._current_table)
        if self._current_table is None:
            self._eligibility = EditEligibility()
            allowed = False
            tip = ""
        else:
            self._eligibility = check_edit_eligibility(
                self.filepath, compact=self._compact, snapshot=self._snapshot_mode,
                is_view=kind == "view", locator=self._locator)
            allowed = self._eligibility.allowed
            tip = self._eligibility.message()
        editing = allowed and self._edit_unlocked
        self.btn_edit.blockSignals(True)
        self.btn_edit.setEnabled(allowed)
        self.btn_edit.setChecked(editing)
        self.btn_edit.blockSignals(False)
        self.btn_edit.setText(tr("Editing") if editing else tr("Read-Only"))
        self.btn_edit.setToolTip(tip)
        triggers = QTableView.EditTrigger
        self.table_view.setEditTriggers(
            triggers.DoubleClicked | triggers.EditKeyPressed if editing else triggers.NoEditTriggers)
        model = self._model()
        if model is not None:
            model.set_editing_enabled(editing)
        self._selection_timer.start()

    @property
    def is_editing(self) -> bool:
        return self.btn_edit.isChecked()

    def _on_edit_toggled(self, checked: bool) -> None:
        if checked or self._guard_staged():
            self._edit_unlocked = checked
        self._refresh_eligibility()

    def _on_staged_changed(self) -> None:
        model = self._model()
        if model is not None:
            self.pending_bar.set_state(len(self.staged_edits()), model.can_undo)
            self._selection_timer.start()

    def undo_change(self) -> None:
        model = self._model()
        if model is not None:
            model.undo()

    def discard_changes(self) -> None:
        self._pending_staged = []
        model = self._model()
        if model is not None:
            model.discard_staged()
        self.pending_bar.set_state(0, False)

    def preview_changes(self) -> None:
        self.cell_delegate.commit_open_editor()
        SqlPreviewDialog(generate_update_sql(self.staged_edits()), self).exec()

    def save_changes(self) -> bool:
        """Write all staged edits in one transaction; on failure they stay staged."""
        self.cell_delegate.commit_open_editor()
        edits = self.staged_edits()
        if not edits:
            return True
        # The file may have been locked or moved since editing was unlocked.
        self._refresh_eligibility()
        if not self._eligibility.allowed:
            self._show_error(safe_tr("Could not save changes: %s", self._eligibility.message()))
            return False
        # A half-read SELECT holds a shared lock that would block the commit.
        real = os.path.realpath(self.filepath)
        panels = [p for p in list(_open_panels) if isValid(p) and os.path.realpath(p.filepath) == real]
        if any(panel._export_job.is_running for panel in panels):
            self._show_error(safe_tr("Could not save changes: %s", tr("Exporting…")))
            return False
        suspended = [(panel, panel._suspend_readers()) for panel in panels]
        error = ""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            commit_staged_edits(self.filepath, edits)
        except (SqliteEditError, sqlite3.Error, ValueError, OverflowError, OSError) as exc:
            _log.warning("Saving cell edits to %s failed: %s", self.filepath, exc)
            error = str(exc)
        finally:
            QApplication.restoreOverrideCursor()
            for panel, state in suspended:
                panel._resume_readers(state, keep_staged=panel is not self or bool(error))
        if error:
            self._show_error(safe_tr("Could not save changes: %s", error))
            return False
        self.error_banner.hide()
        return True

    def _suspend_readers(self) -> _Suspended:
        """Stop every query of this panel and close its table cursor."""
        state = _Suspended(self._current_cell(), self.staged_edits(), self._model() is not None)
        self._cancel_row_counts()
        self._cancel_table_job()
        job = self._search_job
        self._search_job = None
        self._search_generation += 1
        if job is not None:
            job.cancel()
        self._count_slot.cancel()
        self.inspector_drawer.invalidate_stats()
        self.global_search.cancel_search()
        self.overview.cancel_check()
        if self.sql_console.is_running:
            self.sql_console.cancel_query()
        self._set_model(None)
        self._close_active_cursor()
        self._close_table_conn()
        return state

    def _resume_readers(self, state: _Suspended, *, keep_staged: bool) -> None:
        self._pending_staged = list(state.staged) if keep_staged else []
        self._pending_cell = state.cell
        self.pending_bar.set_state(len(self._pending_staged), False)
        if self._conn is None:
            return
        self._start_row_counts(self.filepath)
        if self._active_search_query:
            self._start_table_search()
        elif state.had_rows or self._current_table:
            self._reload_current_table()

    # ------------------------------------------------------------------
    # Inspector, selection summary
    # ------------------------------------------------------------------

    def _on_inspector_toggled(self, checked: bool) -> None:
        # The overview has no current cell to inspect.
        self.inspector_drawer.setVisible(checked and self.page_stack.currentIndex() == 0)
        if checked:
            self._sync_selection()

    def _current_cell(self) -> Optional[tuple[int, str]]:
        index = self.table_view.currentIndex()
        model = self._model()
        return (index.row(), model.column_name(index.column())) if index.isValid() and model is not None else None

    def _sync_selection(self) -> None:
        """Bring the status strip and the inspector in line with the grid selection."""
        model = self._model()
        selection = self.table_view.selectionModel()
        text = ""
        if model is not None and selection is not None:
            cells = selection.selection()
            count = sum(r.width() * r.height() for r in cells)
            if count > MAX_SUMMARY_CELLS:
                text = safe_tr("%d selected", count)
            elif count > 1:
                summary = model.selection_summary(cells)
                text = safe_tr("%d selected", summary.count)
                if summary.avg is not None:
                    text += f"   COUNT {summary.numeric_count:,}   SUM {summary.sum:,.10g}   AVG {summary.avg:,.6g}"
        self.selection_label.setText(text)
        if self.view_tabs.currentIndex() == TAB_CONSOLE:
            return  # the console reports its own cells
        index = self.table_view.currentIndex()
        if model is not None and index.isValid():
            self.inspector_drawer.show_model_cell(model, index.row(), index.column(), self._fk_targets())
        else:
            self.inspector_drawer.clear()

    def _on_drawer_edit(self, row: int, col: int, value: object) -> None:
        model = self._model()
        if model is not None:
            model.stage_edit(row, col, value)
        self._selection_timer.start()  # also resets a field whose edit was refused

    def _stats_job(self, column: str) -> Optional[ColumnStatsRunnable]:
        if not self.filepath or not self._current_table:
            return None
        query = self._table_query()
        return ColumnStatsRunnable(self.filepath, self._current_table, column, query.conditions, query.raw_where)

    def _pop_out_value(self, column: str, value: object) -> None:
        CellBlobInspectorDialog(column, value, self).exec()

    # ------------------------------------------------------------------
    # Search (full-table background parameterized LIKE + match stepping)
    # ------------------------------------------------------------------

    def show_search_bar(self) -> None:
        self.show_workspace(TAB_DATA)
        self.search_bar.show_and_focus()

    def show_global_search(self) -> None:
        """Open the Global Search tab; the grid and its staged edits stay as they are."""
        self.show_workspace(TAB_SEARCH)
        self.global_search.focus_query()

    def show_workspace(self, tab: int) -> None:
        if self.page_stack.currentIndex() != 0:
            self.page_stack.setCurrentIndex(0)
            self._show_current_in_tree()
        self.view_tabs.setCurrentIndex(tab)

    def _set_search_text(self, text: str) -> None:
        self.search_bar.search_input.blockSignals(True)
        try:
            self.search_bar.search_input.setText(text)
        finally:
            self.search_bar.search_input.blockSignals(False)

    def _leave_search(self) -> bool:
        """Return from search results to the whole table; False when staged edits keep them."""
        if not self._active_search_query:
            self._cancel_table_search()
            return True
        query = self._active_search_query
        if not self._guard_staged():
            self._set_search_text(query)
            return False
        self._cancel_table_search()
        self._active_search_query = ""
        if self._current_table:
            self._reload_current_table()
        return True

    def _on_search_closed(self) -> None:
        if not self._leave_search():
            self.search_bar.show()
            return
        self.search_bar.hide()
        self.table_view.setFocus()

    def _on_search_text_changed(self, text: str) -> None:
        if not text:
            self._search_timer.stop()
            if self._leave_search():
                self.search_bar.set_match_info(0, 0)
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
        self._set_search_text(query)
        if not query:
            if self._leave_search():
                self.search_bar.set_match_info(0, 0)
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

        if not self._guard_staged():
            self._set_search_text(self._active_search_query)
            return
        self._active_search_query = text
        self._start_table_search()

    def _start_table_search(self) -> None:
        if not self._current_table:
            return
        self._cancel_table_search()
        gen = self._search_generation
        job = _TableSearchRunnable(
            self.filepath,
            self._current_table,
            self._current_headers,
            self._active_search_query,
            gen,
            case_sensitive=self.search_bar.case_sensitive,
            whole_word=self.search_bar.whole_word,
            is_regex=self.search_bar.is_regex,
            table_query=self._table_query(),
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
        restoring = self._pending_cell is not None
        self._set_model(None)
        self._close_active_cursor()
        self._current_headers = list(result.headers)
        self._install_rows(iter(result.rows), result.headers)

        self._search_matches = list(result.match_cells)
        suffix = "+" if result.truncated else ""
        self.row_count_label.setText(safe_tr("%d%s matching rows", len(result.rows), suffix))
        if not self._search_matches:
            self._search_match_pos = -1
            self.search_bar.set_match_info(0, 0)
        elif not restoring:
            self._focus_search_match(0)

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
    # Filters, sorting, columns
    # ------------------------------------------------------------------

    def _table_query(self) -> TableQuery:
        return TableQuery(
            tuple(self.filter_bar.conditions), self.filter_bar.raw_where, tuple(self._sorts), self._locator)

    def _refresh_rows(self) -> None:
        """Re-run the grid's query after its filter or sort order changed."""
        if self._active_search_query:
            self._start_table_search()
        else:
            self._reload_current_table()

    def _on_filters_changed(self) -> None:
        self.error_banner.hide()
        self.inspector_drawer.invalidate_stats()
        self._start_filtered_count()
        self._refresh_rows()

    def _validate_where(self, expression: str) -> Optional[str]:
        if self._conn is None or not self._current_table:
            return None
        return validate_where(self._conn, self._current_table, expression)

    def _add_filter(self, condition: object) -> None:
        if isinstance(condition, FilterCondition) and self.filter_bar.add_condition(condition):
            self.view_tabs.setCurrentIndex(TAB_DATA)

    def _start_filtered_count(self) -> None:
        self._filtered_count = None
        self._count_slot.cancel()
        query = self._table_query()
        if query.is_filtered and self._current_table:
            self._count_slot.start(FilteredCountJob(self.filepath, self._current_table, query))

    def _on_filtered_count(self, count: object) -> None:
        if isinstance(count, int):
            self._filtered_count = count
            self._update_row_count_label()

    def _apply_hidden_columns(self, *_args: object) -> None:
        hidden = self.filter_bar.hidden_columns
        for col, name in enumerate(self._current_headers):
            self.table_view.setColumnHidden(col, name in hidden)

    def _open_filter_in_console(self) -> None:
        if not self._current_table:
            return
        query = self._table_query()
        where = query.raw_where or conditions_to_where_sql(query.conditions)
        sql = f"SELECT *\nFROM {quote_sqlite_identifier(self._current_table)}"
        if where:
            sql += f"\nWHERE {where}"
        if query.sorts:
            sql += "\n" + build_order_by(query.sorts).strip()
        self.sql_console.set_query(sql + "\nLIMIT 1000;")
        self.view_tabs.setCurrentIndex(TAB_CONSOLE)
        self.sql_console.editor.setFocus()

    @property
    def sort_column(self) -> Optional[str]:
        return self._sorts[0].column if self._sorts else None

    @property
    def sort_order(self) -> Qt.SortOrder:
        ascending = not self._sorts or self._sorts[0].ascending
        return Qt.SortOrder.AscendingOrder if ascending else Qt.SortOrder.DescendingOrder

    def _on_header_clicked(self, logical_index: int, additive: Optional[bool] = None) -> None:
        """Sort by one column, or with Shift add, flip, then drop it as a further sort key."""
        if not self._current_table or not 0 <= logical_index < len(self._current_headers):
            return
        if additive is None:
            additive = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        name = self._current_headers[logical_index]
        present = next((s for s in self._sorts if s.column == name), None)
        flipped = SortSpec(name, not present.ascending) if present else SortSpec(name)
        if not additive:
            sorts = [flipped]
        elif present is None:
            sorts = [*self._sorts, flipped]
        elif present.ascending:
            sorts = [flipped if s is present else s for s in self._sorts]
        else:
            sorts = [s for s in self._sorts if s is not present]
        self.set_sorts(sorts)

    def set_sorts(self, sorts: Sequence[SortSpec]) -> bool:
        if list(sorts) == self._sorts:
            return True
        if not self._guard_staged():
            return False
        self._sorts = list(sorts)
        self._refresh_rows()
        return True

    # ------------------------------------------------------------------
    # Foreign keys, global search results, and the way back
    # ------------------------------------------------------------------

    def _fk_targets(self) -> dict[str, str]:
        return {column: keys[0].target_table for column, keys in self._foreign_keys.items()}

    def _resolve_table(self, name: str) -> Optional[str]:
        """Existing table for a name as spelled in a foreign-key clause."""
        folded = name.lower()
        return next((n for kind, n, *_ in self._all_objects if kind == "table" and n.lower() == folded), None)

    def follow_foreign_key(self, row: int, col: int) -> bool:
        """Show the row referenced by a foreign-key cell."""
        model = self._model()
        if model is None or self._conn is None:
            return False
        keys = self._foreign_keys.get(model.column_name(col), [])
        target = self._resolve_table(keys[0].target_table) if keys else None
        if target is None:
            if keys:
                self._show_error(safe_tr("The referenced table \"%s\" does not exist.", keys[0].target_table))
            return False
        headers = model.headers
        values = [model.raw_value(row, headers.index(k.from_col)) if k.from_col in headers else None for k in keys]
        if any(v is None for v in values):
            return False
        columns = [k.to_col for k in keys]
        if not all(columns):  # REFERENCES without columns means the primary key
            metas = load_column_meta(self._conn, target)
            columns = [m.name for m in sorted((m for m in metas if m.pk), key=lambda m: m.pk)]
        if len(columns) != len(values):
            return False
        conditions = [FilterCondition(c, FilterOp.EQ, v) for c, v in zip(columns, values, strict=True)]
        return self._jump_to(target, conditions, "", columns[0])

    def _open_search_result(self, table: str, row_key: object, column: str, value: object) -> None:
        """Isolate the row of a Global Search match in the grid."""
        conditions: list[FilterCondition] = []
        raw_where = ""
        if not isinstance(row_key, RowKey):
            conditions = [FilterCondition(column, FilterOp.EQ, value)]
        elif row_key.is_rowid:
            raw_where = f"{row_key.columns[0]} = {format_sql_literal(row_key.values[0])}"
        else:
            conditions = [
                FilterCondition(c, FilterOp.EQ, v) for c, v in zip(row_key.columns, row_key.values, strict=True)]
        self._jump_to(table, conditions, raw_where, column)

    def _jump_to(
        self, table: str, conditions: Sequence[FilterCondition], raw_where: str, column: str
    ) -> bool:
        if not self._guard_staged():
            return False
        if self._current_table:
            query = self._table_query()
            self._history.append(_Location(
                self._current_table, query.conditions, query.raw_where, query.sorts, self._current_cell()))
        self._open_location(_Location(table, tuple(conditions), raw_where, (), (0, column)))
        return True

    def go_back(self) -> bool:
        """Return to where the last foreign-key or search jump started."""
        if not self._history or not self._guard_staged():
            return False
        self._open_location(self._history.pop())
        return True

    def _open_location(self, location: _Location) -> None:
        self._open_table(
            location.table, conditions=location.conditions, raw_where=location.raw_where,
            sorts=location.sorts, cell=location.cell)
        self.show_workspace(TAB_DATA)
        self._show_current_in_tree()

    def _update_breadcrumb(self) -> None:
        self.btn_back.setVisible(bool(self._history))
        if self._history:
            self.btn_back.setText(f"‹ {self._history[-1].table}".replace("&", "&&"))
        self.breadcrumb_label.setVisible(bool(self._history))
        trail = [location.table for location in self._history][-3:]
        prefix = "… › " if len(self._history) > 3 else ""
        self.breadcrumb_label.setText(f"{prefix}{' › '.join([*trail, self._current_table or ''])}")

    # ------------------------------------------------------------------
    # Cell / BLOB Inspector & Export
    # ------------------------------------------------------------------

    def create_cell_inspector(self, index: QModelIndex) -> Optional[CellBlobInspectorDialog]:
        """Build a ``CellBlobInspectorDialog`` for *index* without blocking."""
        model = self._model()
        if not index.isValid() or model is None:
            return None
        name = model.column_name(index.column()) or f"col_{index.column()}"
        return CellBlobInspectorDialog(name, model.raw_value(index.row(), index.column()), self)

    def _on_cell_clicked(self, index: QModelIndex) -> None:
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier and index.data(ForeignKeyRole):
            self.follow_foreign_key(index.row(), index.column())

    def _on_cell_double_clicked(self, index: QModelIndex) -> None:
        model = self._model()
        if model is not None and model.can_edit(index.row(), index.column()):
            if not index.flags() & Qt.ItemFlag.ItemIsEditable:  # a BLOB, long or multi-line text
                self.show_inspector(TAB_CELL)
            return  # otherwise the grid opened an inline editor
        self._inspect_cell(index)

    def _inspect_cell(self, index: QModelIndex) -> None:
        dlg = self.create_cell_inspector(index)
        if dlg is not None:
            dlg.exec()

    def show_inspector(self, tab: int) -> None:
        self.inspector_drawer.tabs.setCurrentIndex(tab)
        self.btn_inspector.setChecked(True)

    def inspect_current_cell(self) -> None:
        """Open the Cell / BLOB Inspector for the currently focused table cell."""
        idx = self.table_view.currentIndex()
        if not idx.isValid():
            model = self.table_view.model()
            if model is None or not model.rowCount() or not model.columnCount():
                return
            idx = model.index(0, 0)
        self._inspect_cell(idx)

    def _selected_rows(self) -> list[int]:
        selection = self.table_view.selectionModel()
        if selection is None:
            return []
        return sorted({r for cells in selection.selection() for r in range(cells.top(), cells.bottom() + 1)})

    def export_current_table(self, fmt: str, target_path: str) -> int:
        """Export the stored rows matching the active filters and quick find, in the current order."""
        if not self.filepath or not self._current_table:
            return 0
        return self._export_work(fmt, target_path)(JobContext(lambda _count: None))

    def _export_work(self, fmt: str, target_path: str) -> Callable[[JobContext], int]:
        """What a worker needs to export the current table, whatever is shown meanwhile."""
        filepath, table, query = self.filepath, self._current_table or "", self._table_query()
        columns, search = list(self._current_headers), self._active_search_query or None

        def work(context: JobContext) -> int:
            headers, rows = stream_table_rows(
                filepath, table, columns=columns, search_text=search, sorts=query.sorts,
                conditions=query.conditions, raw_where=query.raw_where, cancelled=context.cancelled)

            def counted() -> Iterator[Sequence[Any]]:
                with closing(rows):
                    for count, row in enumerate(rows):
                        if count % 1000 == 0:
                            context.check()
                            if count and count % 50_000 == 0:
                                context.publish(count)
                        yield row

            return export_rows(fmt, target_path, table, headers, counted())

        return work

    def start_export(self, fmt: str, target_path: str) -> None:
        """Export the current table on a worker, with its progress below the grid."""
        self.job_bar.show_progress(tr("Exporting…"))
        self._export_job.start(
            self._export_work(fmt, target_path),
            on_partial=lambda count: self.job_bar.show_progress(f"{tr('Exporting…')}  {count:,}"),
            on_done=lambda count: self.job_bar.show_outcome(safe_tr("Exported %d rows", count)),
            on_error=self._on_export_failed)

    def _on_export_failed(self, error: Exception) -> None:
        self.job_bar.reset()
        self._show_error(safe_tr("Export failed: %s", str(error)))

    def export_selection(self, fmt: str, target_path: str) -> int:
        """Export the stored values of every row with a selected cell."""
        model = self._model()
        if model is None or not self._current_table:
            return 0
        return export_selected_rows(
            fmt, target_path, self._current_table, model.headers, model.raw_rows, self._selected_rows())

    def _export_table_dialog(self, fmt: str, *, selected: bool = False) -> None:
        if not self._current_table:
            return
        self.cell_delegate.commit_open_editor()
        if self.staged_edits() and not confirm_export_without_changes(self):
            return
        safe_base = re.sub(r"[^\w.-]+", "_", self._current_table)
        titles = {
            "csv": (tr("Export Table as CSV"), tr("CSV Files (*.csv);;All Files (*)")),
            "json": (tr("Export Table as JSON"), tr("JSON Files (*.json);;All Files (*)")),
            "sql": (tr("Export Table as SQL"), tr("SQL Files (*.sql);;All Files (*)")),
            "md": (tr("Export as Markdown…"), f"{tr('Markdown Files (*.md)')};;{tr('All Files (*)')}"),
        }
        title, file_filter = titles[fmt]
        path, _ = QFileDialog.getSaveFileName(self, title, f"{safe_base}.{fmt}", file_filter)
        if not path:
            return
        if os.path.exists(path) and os.path.samefile(path, self.filepath):
            self._show_error(safe_tr("Cannot copy file '%s' onto itself", os.path.basename(path)))
            return
        if not selected:
            self.start_export(fmt, path)
            return
        try:
            self.export_selection(fmt, path)
        except Exception as exc:
            _log.warning("Export failed for table %s: %s", self._current_table, exc)
            self._show_error(safe_tr("Export failed: %s", str(exc)))

    # ------------------------------------------------------------------
    # Clipboard & Context Menus
    # ------------------------------------------------------------------

    def copy_selection_to_clipboard(self) -> None:
        """Copy selected visible cells to clipboard as Tab-Separated Values (TSV)."""
        selection = self.table_view.selectionModel()
        model = self.table_view.model()
        if selection is None or model is None:
            return
        cells = {
            (i.row(), i.column()): i for i in selection.selectedIndexes()
            if not self.table_view.isColumnHidden(i.column())
        }
        if not cells:
            return
        cols = sorted({c for _, c in cells})
        lines = []
        for r in sorted({r for r, _ in cells}):
            values = (cells.get((r, c)) for c in cols)
            lines.append("\t".join("" if i is None else str(i.data() or "") for i in values))
        QApplication.clipboard().setText("\n".join(lines))

    def build_cell_menu(self, index: QModelIndex) -> QMenu:
        menu = QMenu(self)
        model = self._model()
        if index.isValid() and model is not None:
            row, col = index.row(), index.column()
            name, value = model.column_name(col), model.raw_value(row, col)
            menu.addAction(tr("Inspect Cell / BLOB…")).triggered.connect(lambda: self._inspect_cell(index))
            target = index.data(ForeignKeyRole)
            if target:
                menu.addAction(safe_tr("Go to the \"%s\" row this refers to", target)).triggered.connect(
                    lambda: self.follow_foreign_key(row, col))
            menu.addSeparator()
            for text, op in (
                (tr("Filter by This Value"), FilterOp.EQ), (tr("Exclude This Value"), FilterOp.NE)
            ):
                condition = FilterCondition(name, op, value)
                menu.addAction(text).triggered.connect(lambda _checked=False, c=condition: self._add_filter(c))
            for text, ascending in ((tr("Sort Ascending"), True), (tr("Sort Descending"), False)):
                menu.addAction(text).triggered.connect(
                    lambda _checked=False, a=ascending: self.set_sorts([SortSpec(name, a)]))
            if model.can_edit(row, col):
                menu.addSeparator()
                set_null = menu.addAction(tr("Set NULL"))
                set_null.setEnabled(value is not None)
                set_null.triggered.connect(lambda: self._on_drawer_edit(row, col, None))
            menu.addSeparator()
            text = _format_cell_value(value)
            menu.addAction(tr("Copy Cell Value")).triggered.connect(lambda: self._copy_to_clipboard(text))
        copy_selection = menu.addAction(tr("Copy Selection (TSV)"))
        copy_selection.setShortcut(QKeySequence.StandardKey.Copy)
        copy_selection.triggered.connect(self.copy_selection_to_clipboard)
        return menu

    def _show_cell_context_menu(self, pos) -> None:
        menu = self.build_cell_menu(self.table_view.indexAt(pos))
        menu.exec(self.table_view.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _show_table_context_menu(self, pos) -> None:
        obj = self.object_tree.object_at(self.object_tree.itemAt(pos))
        if obj is None or obj.kind in (KIND_OVERVIEW, KIND_COLUMN):
            return
        menu = QMenu(self)
        meta = next((m for m in self._all_objects if m[1] == obj.name), None)
        if meta is not None:
            menu.addAction(tr("Query in SQL Console")).triggered.connect(
                lambda: self._open_table_in_sql_console(obj.name))
        menu.addAction(tr("Copy Table Name") if meta is not None else tr("Copy Name")).triggered.connect(
            lambda: self._copy_to_clipboard(obj.name))
        if meta is not None and meta[3]:
            menu.addAction(tr("Copy DDL (Schema)")).triggered.connect(lambda: self._copy_to_clipboard(meta[3]))
        menu.exec(self.object_tree.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _open_table_in_sql_console(self, table_name: str) -> None:
        self.sql_console.set_query(f"SELECT * FROM {quote_sqlite_identifier(table_name)} LIMIT 100;")
        self.show_workspace(TAB_CONSOLE)
        self.sql_console.editor.setFocus()

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            QApplication.clipboard().setText(text)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _on_toggle_ddl(self, checked: bool) -> None:
        self.ddl_edit.setVisible(checked)
        self.btn_toggle_ddl.setText(tr("Hide Schema DDL") if checked else tr("Show Schema DDL"))
        if checked:
            self.view_tabs.setCurrentIndex(TAB_DATA)
            self.right_splitter.setSizes([450, 150])

    # ------------------------------------------------------------------
    # Database loading & table navigation
    # ------------------------------------------------------------------

    def load(self, filepath: str) -> None:
        self._release_data_source()
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self._edit_unlocked = False
        self._snapshot_mode = False
        self._reset_content()
        self._update_notice()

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
            opened = open_read_only(filepath)
            self._conn = opened.connection
            self._snapshot_mode = opened.snapshot
            self._update_notice()
            self.sql_console.set_database(filepath)
            rows = self._conn.execute(
                "SELECT type, name, sql, tbl_name FROM sqlite_master "
                "WHERE type IN ('table', 'view', 'index', 'trigger') AND name NOT LIKE 'sqlite_%' "
                "ORDER BY CASE type WHEN 'table' THEN 1 ELSE 2 END, name ASC"
            ).fetchall()
            # Row counts are filled in by a background worker (see _start_row_counts).
            self._all_objects = [
                (kind, name, ROW_COUNT_PENDING, sql or "") for kind, name, sql, _ in rows if kind in ("table", "view")]
            if not self._all_objects:
                self._show_error(tr("Database contains no tables or views."))
                self._release_data_source()
                self._load_empty_table()
                return

            names = [name for _, name, *_ in self._all_objects]
            info = load_database_info(self._conn, filepath)
            self.object_tree.set_objects([
                TreeObject(kind, name, "" if kind in ("table", "view") else owner) for kind, name, _, owner in rows])
            self.overview.set_database(filepath, info, names)
            self.global_search.set_database(filepath, [(kind, name) for kind, name, *_ in self._all_objects])
            self.sql_console.editor.set_schema({name: self._column_names(name) for name in names})
            self._update_summary()
            _open_panels.add(self)
            visible = self.object_tree.table_names()
            if visible:
                self._open_table(visible[0])
                self._show_current_in_tree()
            self._start_row_counts(filepath)
        except Exception as e:
            _log.warning("Failed to read SQLite database %s: %s", filepath, e)
            self._show_error(safe_tr("Could not open SQLite database: %s", str(e)))
            self._release_data_source()
            self._load_empty_table()

    def _column_names(self, table: str) -> list[str]:
        if self._conn is None:
            return []
        try:
            return [m.name for m in load_column_meta(self._conn, table)]
        except sqlite3.Error:  # a broken view has no columns to offer
            return []

    def _load_schema(self, name: str) -> Optional[TableSchema]:
        return load_table_schema(self._conn, name) if self._conn is not None else None

    def _object_type(self, name: Optional[str]) -> str:
        return next((kind for kind, n, *_ in self._all_objects if n == name), "table")

    def _update_summary(self) -> None:
        if not self._all_objects:
            self.summary_label.clear()
            return
        tables = sum(kind == "table" for kind, *_ in self._all_objects)
        parts = [safe_tr("Tables (%d)", tables), safe_tr("Views (%d)", len(self._all_objects) - tables)]
        with suppress(OSError):
            parts.append(format_size(os.path.getsize(self.filepath)))
        self.summary_label.setText("  ·  ".join(parts))

    def _start_row_counts(self, filepath: str) -> None:
        self._cancel_row_counts()
        names = [name for _, name, _, _ in self._all_objects]
        if not names:
            return
        job = _RowCountRunnable(filepath, names, self._count_generation)
        job.signals.counted.connect(self._on_row_counted, Qt.ConnectionType.QueuedConnection)
        job.signals.estimated.connect(self._on_rows_estimated, Qt.ConnectionType.QueuedConnection)
        self._count_job = job
        QThreadPool.globalInstance().start(job)

    def _cancel_row_counts(self) -> None:
        """Stop the running count job; its late results are ignored via the generation."""
        self._count_generation += 1
        job = self._count_job
        self._count_job = None
        if job is not None:
            job.cancel()

    def _on_rows_estimated(self, generation: int, counts: dict[str, int]) -> None:
        """Show rough numbers for the large tables until they are counted."""
        if generation != self._count_generation:
            return
        self._estimates = counts
        for name, count in counts.items():
            self.object_tree.set_row_count(name, count, approximate=True)
            self.overview.set_row_count(name, count, approximate=True)
        if self._current_table in counts:
            self._update_row_count_label()

    def _on_row_counted(self, generation: int, name: str, count: int) -> None:
        if generation != self._count_generation:
            return
        self._estimates.pop(name, None)
        for idx, (obj_type, obj_name, _, ddl) in enumerate(self._all_objects):
            if obj_name == name:
                self._all_objects[idx] = (obj_type, obj_name, count, ddl)
                break
        else:
            return
        self.object_tree.set_row_count(name, count)
        self.overview.set_row_count(name, count)
        if self._current_table == name:
            self._update_row_count_label()

    def _update_row_count_label(self) -> None:
        """Total or filtered row count; quick find reports its own number of matches."""
        if self._active_search_query:
            return
        total = next((c for _, n, c, _ in self._all_objects if n == self._current_table), ROW_COUNT_UNKNOWN)
        mark = ""
        if total < 0 and self._current_table in self._estimates:
            total, mark = self._estimates[self._current_table], "~"
        if self._filtered_count is not None and self.filter_bar.is_active:
            if total >= 0:
                text = f"{self._filtered_count} / {mark}{safe_tr('%d rows', total)}"
            else:
                text = safe_tr("%d matching rows", self._filtered_count)
        elif self.filter_bar.is_active:
            text = tr("Loading…")
        else:
            text = f"{mark}{safe_tr('%d rows', total)}" if total >= 0 else ""
        self.row_count_label.setText(text)

    def _update_notice(self) -> None:
        if self._snapshot_mode:
            self.notice_label.setText(tr(
                "Opened as a read-only snapshot: this database uses write-ahead logging in a "
                "folder you cannot write to, so changes not yet checkpointed are not shown."))
            self.notice_label.show()
        else:
            self.notice_label.hide()

    def _show_current_in_tree(self) -> None:
        if self.page_stack.currentIndex() == 1:
            self.object_tree.show_current(KIND_OVERVIEW)
        elif self._current_table:
            self.object_tree.show_current(KIND_TABLE, self._current_table)

    def _on_name_filter_changed(self, text: str) -> None:
        self.object_tree.set_filter(text)
        self._show_current_in_tree()  # the open table may be listed again

    def _on_object_selected(self, kind: str, name: str, owner: str) -> None:
        if self.staged_edits():
            # Prompting inside the mouse press would leave the tree half-selected.
            self._show_current_in_tree()
            QTimer.singleShot(0, self, lambda: self._open_object(kind, name, owner))
        else:
            self._open_object(kind, name, owner)

    def _open_object(self, kind: str, name: str, owner: str) -> bool:
        if kind == KIND_OVERVIEW:
            return self.show_overview()
        if kind in (KIND_INDEX, KIND_TRIGGER):
            opened = owner in [n for _, n, *_ in self._all_objects] and self._select_table(owner)
            if opened:
                self.show_workspace(TAB_SCHEMA)
                self.schema_explorer.tabs.setCurrentIndex(1 if kind == KIND_INDEX else 3)
                self.object_tree.show_current(kind, name)
            return opened
        return self._select_table(owner if kind == KIND_COLUMN else name, sync_tree=kind != KIND_COLUMN)

    def show_overview(self) -> bool:
        """Show the Database Overview page; False when staged edits keep the table open."""
        if not self._guard_staged():
            self._show_current_in_tree()
            return False
        self.page_stack.setCurrentIndex(1)
        self._show_current_in_tree()
        return True

    def select_table(self, name: str) -> bool:
        """Open the table or view *name* unless the user keeps editing the current one."""
        names = [n for _, n, *_ in self._all_objects]
        actual = name if name in names else self._resolve_table(name)
        return actual is not None and self._select_table(actual)

    def _select_table(self, name: str, *, sync_tree: bool = True) -> bool:
        if name != self._current_table:
            if not self._guard_staged():
                self._show_current_in_tree()
                return False
            self._history.clear()  # a deliberate choice starts a new trail
            self._open_table(name)
        self.page_stack.setCurrentIndex(0)
        if sync_tree:
            self._show_current_in_tree()
        return True

    def _switch_to_table(self, table_name: str) -> None:
        """Open *table_name* unfiltered, dropping any staged edits."""
        self._open_table(table_name)
        self._show_current_in_tree()

    def _open_table(
        self,
        table_name: str,
        *,
        conditions: Sequence[FilterCondition] = (),
        raw_where: str = "",
        sorts: Sequence[SortSpec] = (),
        cell: Optional[tuple[int, str]] = None,
    ) -> None:
        if not self._conn or not table_name:
            return

        # A failure, search or edit of the previous table must not linger over this one.
        self.error_banner.hide()
        self._cancel_table_search()
        self._active_search_query = ""
        self._pending_staged = []
        self._pending_cell = cell
        self._sorts = list(sorts)
        self._no_data_state = False
        self._current_table = table_name

        obj_type = self._object_type(table_name)
        ddl = next((m[3] for m in self._all_objects if m[1] == table_name), "")
        self.table_title_label.setText(f"{table_name} ({obj_type.upper()})")
        self.ddl_edit.setPlainText(ddl)
        try:
            self._columns = load_column_meta(self._conn, table_name)
            self._locator = resolve_row_locator(self._conn, table_name, self._columns)
        except sqlite3.Error as exc:
            _log.debug("Could not read columns of %s: %s", table_name, exc)
            self._columns, self._locator = [], None
        try:
            schema = load_table_schema(self._conn, table_name, ddl=ddl)
        except Exception as exc:  # the data grid still works without the schema page
            _log.debug("Failed to populate schema explorer for %s: %s", table_name, exc)
            schema = None
        self.schema_explorer.set_schema(schema)
        groups: dict[int, list[ForeignKeyInfo]] = {}
        for key in schema.foreign_keys if schema else ():
            groups.setdefault(key.fk_id, []).append(key)
        self._foreign_keys = {}
        for keys in groups.values():
            for key in keys:
                self._foreign_keys.setdefault(key.from_col, keys)

        self.filter_bar.set_table(self._columns)
        self.filter_bar.restore(conditions, raw_where)
        self.inspector_drawer.invalidate_stats()
        self._start_filtered_count()
        self._update_row_count_label()
        self._update_breadcrumb()
        self._reload_current_table()

    def _reload_current_table(self) -> None:
        table_name = self._current_table
        if not self._conn or not table_name:
            return

        self._set_model(None)
        self._close_active_cursor()
        self._cancel_table_job()
        self._update_row_count_label()
        query = self._table_query()

        if self._load_tables_in_background():
            self._start_table_job(table_name, query)
            return

        try:
            cur = self._conn.cursor()
            sql, params = build_table_select_sql(table_name, **query.select_arguments())
            cur.execute(sql, params)
            headers = [desc[0] for desc in cur.description] if cur.description else []
            self._show_table_rows(cur, headers, [])
        except Exception as e:
            _log.warning("Failed to query table %s: %s", table_name, e)
            self._show_error(safe_tr("Error loading table data: %s", str(e)))
            self._load_empty_table()

    def _load_tables_in_background(self) -> bool:
        if self.filter_bar.raw_where:
            return True  # a typed expression can be arbitrarily slow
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

    def _start_table_job(self, table_name: str, query: TableQuery) -> None:
        generation = self._table_generation
        job = _TableLoadRunnable(self.filepath, table_name, generation, 500, query)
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
        self._table_job = None
        self._close_table_conn()
        self._table_conn = result.conn
        self._update_row_count_label()
        self._show_table_rows(result.cursor, result.headers, result.first_rows)

    def _on_table_failed(self, generation: int, message: str) -> None:
        self._table_jobs.pop(generation, None)
        if generation != self._table_generation:
            return
        self._table_job = None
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
        sorted_names = {s.column for s in self._sorts}
        for c in range(cols):
            self.table_view.resizeColumnToContents(c)
            if c < len(self._current_headers) and self._current_headers[c] in sorted_names:
                # The arrow comes from a fallback font that is wider than measured.
                self.table_view.setColumnWidth(c, self.table_view.columnWidth(c) + space("xxl"))
            if self.table_view.columnWidth(c) < 60:
                self.table_view.setColumnWidth(c, 60)
            elif self.table_view.columnWidth(c) > 300:
                self.table_view.setColumnWidth(c, 300)

    def _show_table_rows(self, cur: sqlite3.Cursor, headers: list[str], first_rows: list[tuple]) -> None:
        """Show the rows of a running query; *headers* still include the row-key columns."""
        self._active_cursor = cur

        def rows() -> Iterator[tuple[Any, ...]]:
            try:
                yield from first_rows
                while batch := cur.fetchmany(500):
                    yield from batch
            finally:
                try:
                    cur.close()
                except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                    _log.debug("Failed to close SQLite cursor: %s", exc)

        self._current_headers = headers[self._table_query().key_width:]
        try:
            self._install_rows(rows(), self._current_headers)
        except Exception as e:
            _log.warning("Failed to show table %s: %s", self._current_table, e)
            self._show_error(safe_tr("Error loading table data: %s", str(e)))
            self._load_empty_table()

    def _install_rows(self, rows: Iterator[tuple[Any, ...]], headers: Sequence[str]) -> None:
        """Build the grid model from query rows that start with their row-key values."""
        raw_rows: list[tuple[Any, ...]] = []
        row_keys: list[RowKey] = []
        locator = self._locator
        width = len(locator.columns) if locator else 0

        def display_rows() -> Iterator[list[str]]:
            try:
                for row in rows:
                    if locator is not None:
                        row_keys.append(RowKey.from_locator(locator, row[:width]))
                    values = tuple(row[width:])
                    raw_rows.append(values)
                    yield [_format_cell_value(cell) for cell in values]
            finally:
                close = getattr(rows, "close", None)
                if close is not None:
                    close()

        model = SqliteTableModel(
            display_rows(),
            raw_rows,
            batch_size=500,
            headers=headers,
            parent=self,
            table=self._current_table or "",
            row_keys=row_keys,
            columns=self._columns,
            foreign_keys=self._fk_targets(),
            sorts=self._sorts,
        )
        if model.last_error:
            self._show_error(safe_tr("Error loading table data: %s", model.last_error))
        model.load_error.connect(
            lambda message: self._show_error(safe_tr("Error loading table data: %s", message)))
        staged, self._pending_staged = self._pending_staged, []
        model.restore_staged(staged)
        model.staged_changed.connect(self._on_staged_changed)
        self._set_model(model)
        self._resize_table_columns(model)
        self._apply_hidden_columns()
        self._refresh_eligibility()
        self.pending_bar.set_state(len(staged), False)
        selection = self.table_view.selectionModel()
        selection.selectionChanged.connect(lambda *_: self._selection_timer.start())
        selection.currentChanged.connect(lambda *_: self._selection_timer.start())
        cell, self._pending_cell = self._pending_cell, None
        if cell is not None:
            self._focus_cell(*cell)

    def _focus_cell(self, row: int, column: str) -> None:
        model = self._model()
        if model is None or column not in model.headers:
            return
        while row >= model.rowCount() and model.canFetchMore() and model.rowCount() < MAX_FOCUS_ROWS:
            model.fetchMore()
        if row < model.rowCount():
            index = model.index(row, model.headers.index(column))
            self.table_view.setCurrentIndex(index)
            self.table_view.scrollTo(index)

    def _load_empty_table(self) -> None:
        model = SqliteTableModel(iter([]), [], batch_size=50, headers=[], parent=self)
        self._set_model(model)
        self._close_active_cursor()
        self._no_data_state = True
        self.table_title_label.setText(tr("No Data"))
        self.row_count_label.setText("")
        self._selection_timer.start()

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
        _open_panels.discard(self)
        self._pending_staged = []
        self._export_job.cancel()
        self.job_bar.reset()
        self._estimates = {}
        self._cancel_row_counts()
        self._cancel_table_search()
        self._cancel_table_job()
        self._count_slot.cancel()
        self.inspector_drawer.cleanup()
        self.sql_console.cleanup()
        self.global_search.clear()
        self.overview.clear()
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

    def _reset_content(self) -> None:
        """Forget the previous database in state and widgets; the name filter stays."""
        self._all_objects.clear()
        self._current_table = None
        self._current_headers = []
        self._columns = []
        self._locator = None
        self._foreign_keys = {}
        self._sorts = []
        self._history.clear()
        self._pending_cell = None
        self._filtered_count = None
        self._active_search_query = ""
        self._no_data_state = False
        self.error_banner.hide()
        self.object_tree.set_objects([])
        self.ddl_edit.clear()
        self.schema_explorer.clear()
        self.filter_bar.set_table([])
        self.page_stack.setCurrentIndex(0)
        self.pending_bar.set_state(0, False)
        self.selection_label.clear()
        self._update_summary()
        self._update_breadcrumb()
        self._refresh_eligibility()

    def cleanup(self) -> None:
        """Close readers and release all rows before resetting the panel UI."""
        super().cleanup()
        self._disconnect_theme_signal()
        self._release_data_source()
        self._reset_content()
        self._selection_timer.stop()
        self._snapshot_mode = False
        self.notice_label.hide()
        self.filter_edit.clear()
        self.search_bar.clear_search()
        self.search_bar.hide()

    def summary_lines(self) -> list[str]:
        return [self.summary_label.text()]

    def retranslate_ui(self) -> None:
        self.left_header.setText(tr("Tables & Views"))
        self.filter_edit.setPlaceholderText(tr("Filter tables..."))
        self.ddl_edit.setPlaceholderText(tr("Schema definition (DDL) will appear here."))
        self.btn_global_search.setText(tr("Global Search"))
        self.btn_global_search.setToolTip(f"{tr('Global Search')} (⇧⌘F / Ctrl+Shift+F)")
        self.btn_export.setText(tr("Export…"))
        labels = (
            tr("Export as CSV…"), tr("Export as JSON…"), tr("Export as SQL (INSERT)…"), tr("Export as Markdown…"))
        actions = (self.action_export_csv, self.action_export_json, self.action_export_sql, self.action_export_md)
        for text, action, selected in zip(labels, actions, self._selected_export_actions, strict=True):
            action.setText(text)
            selected.setText(text)
        self.export_selected_menu.setTitle(tr("Selected Rows"))
        self.btn_inspector.setText(tr("Details"))
        self.btn_inspector.setToolTip(tr("Toggle Inspector"))
        for index, title in enumerate((tr("Data"), tr("Schema"), tr("SQL Console"), tr("Global Search"))):
            self.view_tabs.setTabText(index, title)
        for widget in (
            self.object_tree, self.filter_bar, self.schema_explorer, self.sql_console, self.global_search,
            self.overview, self.inspector_drawer, self.pending_bar, self.search_bar,
        ):
            widget.retranslate_ui()
        if self._current_table is None:
            self.table_title_label.setText(tr("No Data") if self._no_data_state else tr("No Table Selected"))
            self.row_count_label.setText("")
        else:
            self._update_row_count_label()
        self.btn_toggle_ddl.setText(
            tr("Hide Schema DDL") if self.btn_toggle_ddl.isChecked() else tr("Show Schema DDL"))
        self._update_notice()
        self._update_summary()
        self._refresh_eligibility()
