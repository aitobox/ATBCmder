"""Search one value across every table of a SQLite database."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import space

from .sqlite_jobs import JobSlot, ReadOnlyJob
from .sqlite_query_builder import resolve_row_locator
from .sqlite_readonly import escape_like_pattern, load_column_meta, quote_sqlite_identifier
from .sqlite_writer import RowKey

MAX_MATCHES_PER_TABLE = 200
MAX_TOTAL_MATCHES = 2_000
_FETCH = 200
_PREVIEW_CHARS = 200
#: OR operands per group; SQLite caps expression depth at 1000.
_OR_GROUP = 200


@dataclass(frozen=True)
class SearchOptions:
    case_sensitive: bool = False
    exact: bool = False
    regex: bool = False


@dataclass(frozen=True)
class SearchMatch:
    table: str
    row_key: Optional[RowKey]
    column: str
    value: Any


@dataclass
class TableMatches:
    """Matches found in one table; ``error`` is set when it could not be searched completely."""

    table: str
    matches: list[SearchMatch] = field(default_factory=list)
    truncated: bool = False
    error: str = ""


def compile_search(query: str, options: SearchOptions) -> re.Pattern[str]:
    """Pattern deciding a match; raises ``re.error`` for an invalid regular expression."""
    body = query if options.regex else re.escape(query)
    if options.exact:
        body = rf"\A(?:{body})\Z"
    return re.compile(body, 0 if options.case_sensitive else re.IGNORECASE)


class GlobalDbSearchRunnable(ReadOnlyJob):
    """Scans *tables* in order and publishes one :class:`TableMatches` per table with a hit or error."""

    def __init__(
        self,
        filepath: str,
        tables: Sequence[str],
        query: str,
        options: SearchOptions,
        *,
        per_table: int = MAX_MATCHES_PER_TABLE,
        total: int = MAX_TOTAL_MATCHES,
    ) -> None:
        super().__init__(filepath)
        self._tables = list(tables)
        self._query = query
        self._options = options
        self._pattern = compile_search(query, options)
        self._per_table = per_table
        self._total = total

    def work(self, conn: sqlite3.Connection) -> None:
        # Damaged text must not end the scan of a whole table.
        conn.text_factory = lambda raw: raw.decode("utf-8", "replace")
        left = self._total
        for table in self._tables:
            self.check_cancelled()
            found = TableMatches(table)
            if left <= 0:
                found.truncated = True
                self.publish(found)
                return
            try:
                self._scan(conn, found, min(left, self._per_table))
            except sqlite3.Error as exc:
                self.check_cancelled()
                found.error = str(exc)
            left -= len(found.matches)
            if found.matches or found.error:
                self.publish(found)

    def _prefilter(self, columns: Sequence[str]) -> tuple[str, list[Any]]:
        """WHERE clause narrowing the scan; the compiled pattern makes the final decision."""
        # LIKE only folds ASCII case, so it would miss "É" for "é".
        if self._options.regex or not (self._query.isascii() or self._options.case_sensitive):
            return "", []
        pattern = escape_like_pattern(self._query)
        if self._options.exact:
            pattern = pattern[1:-1]
        clauses = [f"(typeof({c}) != 'blob' AND CAST({c} AS TEXT) LIKE ? ESCAPE '\\')" for c in columns]
        groups = ["(" + " OR ".join(clauses[i:i + _OR_GROUP]) + ")" for i in range(0, len(clauses), _OR_GROUP)]
        return " WHERE " + " OR ".join(groups), [pattern] * len(clauses)

    def _scan(self, conn: sqlite3.Connection, found: TableMatches, limit: int) -> None:
        metas = load_column_meta(conn, found.table)
        names = [m.name for m in metas if m.hidden != 1]
        if not names:
            return
        locator = resolve_row_locator(conn, found.table, metas)
        keys = locator.select_expressions() if locator else []
        quoted = [quote_sqlite_identifier(n) for n in names]
        values = [f"CASE WHEN typeof({c}) != 'blob' THEN {c} END" for c in quoted]
        where, params = self._prefilter(quoted)
        cur = conn.execute(
            f"SELECT {', '.join([*keys, *values])} FROM {quote_sqlite_identifier(found.table)}{where}", params)
        search = self._pattern.search
        while batch := cur.fetchmany(_FETCH):
            self.check_cancelled()
            for row in batch:
                row_key = RowKey.from_locator(locator, row[:len(keys)]) if locator else None
                for name, value in zip(names, row[len(keys):], strict=True):
                    if value is None or not search(str(value)):
                        continue
                    if len(found.matches) >= limit:
                        found.truncated = True
                        return
                    found.matches.append(SearchMatch(found.table, row_key, name, value))


class GlobalDbSearchWidget(QWidget):
    """Query field, options, and results grouped by table."""

    #: (table name, RowKey or None, column name, matched value)
    result_activated = Signal(str, object, str, object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqliteGlobalSearch")
        self._filepath = ""
        self._objects: list[tuple[str, str]] = []  # (type, name)
        self._count = 0
        self._truncated = False
        self._state = "idle"
        self._message = ""
        self._slot = JobSlot(self)
        self._slot.result.connect(self._on_table)
        self._slot.failed.connect(self._on_failed)
        self._slot.finished.connect(lambda: self._set_state("done"))
        self._setup_ui()
        self.retranslate_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("sm"))
        row = QHBoxLayout()
        self.query_edit = QLineEdit(self)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.returnPressed.connect(self.start_search)
        self.btn_search = QPushButton(self)
        self.btn_search.clicked.connect(self._toggle_search)
        row.addWidget(self.query_edit, 1)
        row.addWidget(self.btn_search)
        layout.addLayout(row)

        options = QHBoxLayout()
        self.scope_combo = QComboBox(self)
        self.scope_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.scope_combo.setMinimumContentsLength(16)
        self.case_check = QCheckBox(self)
        self.exact_check = QCheckBox(self)
        self.regex_check = QCheckBox(self)
        self.views_check = QCheckBox(self)
        self.views_check.toggled.connect(self._fill_scopes)
        for widget in (self.scope_combo, self.case_check, self.exact_check, self.regex_check, self.views_check):
            options.addWidget(widget)
        options.addStretch(1)
        layout.addLayout(options)

        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(3)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tree.itemActivated.connect(self._on_item_activated)
        layout.addWidget(self.tree, 1)
        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

    # -- database ------------------------------------------------------

    def set_database(self, filepath: str, objects: Sequence[tuple[str, str]]) -> None:
        """Search *filepath*, whose tables and views are *objects* as (type, name)."""
        self.clear()
        self._filepath = filepath
        self._objects = list(objects)
        self._fill_scopes()

    def clear(self) -> None:
        self._slot.cancel()
        self._filepath = ""
        self._objects = []
        self.tree.clear()
        self._count = 0
        self._truncated = False
        self._fill_scopes()
        self._set_state("idle")

    def _fill_scopes(self, *_args: object) -> None:
        current = self.scope_combo.currentData()
        self.scope_combo.clear()
        self.scope_combo.addItem(
            tr("All tables and views") if self.views_check.isChecked() else tr("All tables"), None)
        for name in self._names():
            self.scope_combo.addItem(name, name)
        self.scope_combo.setCurrentIndex(max(self.scope_combo.findData(current), 0) if current else 0)

    def _names(self) -> list[str]:
        views = self.views_check.isChecked()
        return [name for kind, name in self._objects if kind == "table" or views]

    # -- searching -----------------------------------------------------

    @property
    def is_searching(self) -> bool:
        return self._slot.is_running

    @property
    def match_count(self) -> int:
        return self._count

    @property
    def is_truncated(self) -> bool:
        return self._truncated

    def focus_query(self) -> None:
        self.query_edit.setFocus()
        self.query_edit.selectAll()

    def _toggle_search(self) -> None:
        if self.is_searching:
            self.cancel_search()
        else:
            self.start_search()

    def start_search(self) -> None:
        query = self.query_edit.text()
        if not query or not self._filepath:
            return
        options = SearchOptions(
            self.case_check.isChecked(), self.exact_check.isChecked(), self.regex_check.isChecked())
        scope = self.scope_combo.currentData()
        try:
            job = GlobalDbSearchRunnable(self._filepath, [scope] if scope else self._names(), query, options)
        except re.error as exc:
            self._on_failed(str(exc))
            return
        self.tree.clear()
        self._count = 0
        self._truncated = False
        self._slot.start(job)
        self._set_state("running")

    def cancel_search(self) -> None:
        if self.is_searching:
            self._slot.cancel()
            self._set_state("cancelled")

    def _on_table(self, found: object) -> None:
        if not isinstance(found, TableMatches):
            return
        self._truncated |= found.truncated
        self._count += len(found.matches)
        if found.matches or found.error:
            suffix = "+" if found.truncated else ""
            group = QTreeWidgetItem(self.tree, [f"{found.table} ({len(found.matches)}{suffix})"])
            if found.error:
                group.setText(2, safe_tr("Search failed: %s", found.error))
            for match in found.matches:
                key = ", ".join(str(v) for v in match.row_key.values) if match.row_key else ""
                preview = " ".join(str(match.value)[:_PREVIEW_CHARS].split())
                item = QTreeWidgetItem(group, [match.column, key, preview])
                item.setData(0, Qt.ItemDataRole.UserRole, match)
            group.setExpanded(True)
        self._render_status()

    def _on_failed(self, message: str) -> None:
        self._message = message
        self._set_state("failed")

    def _on_item_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        match = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(match, SearchMatch):
            self.result_activated.emit(match.table, match.row_key, match.column, match.value)

    def _set_state(self, state: str) -> None:
        self._state = state
        self._render_status()

    def _render_status(self) -> None:
        self.btn_search.setText(tr("Cancel") if self.is_searching else tr("Search"))
        count = f"{self._count:,}" + ("+" if self._truncated else "")
        if self._state == "failed":
            text = safe_tr("Search failed: %s", self._message)
        elif self._state == "idle":
            text = tr("Searches text and numbers in every column. BLOBs are skipped.")
        elif self._state == "running":
            text = safe_tr("Searching… %s matches", count)
        elif self._state == "cancelled":
            text = safe_tr("Search cancelled. %s matches", count)
        else:
            text = safe_tr("%s matches", count)
            if self._truncated:
                text += " — " + tr("only the first matches are shown")
        self.status_label.setText(text)
        self.apply_theme()

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        color = tokens.danger if self._state == "failed" else tokens.secondary
        self.status_label.setStyleSheet(f"color: {color};")

    def retranslate_ui(self) -> None:
        self.query_edit.setPlaceholderText(tr("Search all tables…"))
        self.scope_combo.setAccessibleName(tr("Tables to search"))
        self.case_check.setText(tr("Case Sensitive"))
        self.exact_check.setText(tr("Exact Match"))
        self.regex_check.setText(tr("Regex"))
        self.views_check.setText(tr("Include views"))
        self.tree.setHeaderLabels([tr("Table / Column"), tr("Row"), tr("Value")])
        self._fill_scopes()
        self._render_status()
