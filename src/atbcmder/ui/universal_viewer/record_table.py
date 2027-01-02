"""RecordTable — a read-only, sortable and filterable table for parsed file records.

Rows are plain tuples and stay in one list; sorting and filtering only reorder a list of
row numbers. Tables with hundreds of thousands of rows (symbols, tensors, log lines)
therefore open without creating an item per cell.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space

from .viewer_palette import viewer_palette

Index = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()
Row = Sequence[Any]

#: Rows whose text is measured when columns are fitted.
WIDTH_SAMPLE_ROWS = 200
MAX_COLUMN_WIDTH = 420
MIN_STRETCH_WIDTH = 160
MAX_TOOLTIP_CHARS = 2000


@dataclass(frozen=True)
class Column:
    """One column: a translated title, and how its values look."""

    title: Callable[[], str]
    #: Turns a value into its text; ``str`` with an empty string for ``None`` by default.
    text: Optional[Callable[[Any], str]] = None
    numeric: bool = False
    mono: bool = False
    #: Also takes the width the other columns leave free.
    stretch: bool = False
    #: Fixed initial width; fitted to the content otherwise.
    width: int = 0
    #: Names the :class:`ViewerPalette` colour of a value, or ``None`` for the normal one.
    color: Optional[Callable[[Any], Optional[str]]] = None


def _sort_key(value: Any) -> tuple[int, Any]:
    """Order mixed values: numbers, then text ignoring case, then missing values."""
    if value is None:
        return (2, 0)
    if isinstance(value, (int, float)):
        return (0, value) if value == value else (2, 0)  # NaN sorts with the missing values
    return (1, str(value).casefold())


class RecordModel(QAbstractTableModel):
    """Rows of values with in-place sorting and filtering."""

    def __init__(self, columns: Sequence[Column], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.columns = list(columns)
        self._rows: Sequence[Row] = ()
        self._order: list[int] = []
        self._needle = ""
        self._accept: Optional[Callable[[Row], bool]] = None
        self._search_text: list[str] = []
        self._sort: tuple[int, Qt.SortOrder] = (-1, Qt.SortOrder.AscendingOrder)
        self._mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

    # -- content -----------------------------------------------------------

    def set_rows(self, rows: Sequence[Row], columns: Optional[Sequence[Column]] = None) -> None:
        self.beginResetModel()
        if columns is not None:
            self.columns = list(columns)
            self._sort = (-1, Qt.SortOrder.AscendingOrder)
        self._rows = rows
        self._search_text = []
        self._rebuild_order()
        self.endResetModel()

    def set_filter(self, text: str) -> None:
        self.beginResetModel()
        self._needle = text.strip().casefold()
        self._rebuild_order()
        self.endResetModel()

    def set_row_predicate(self, accept: Optional[Callable[[Row], bool]]) -> None:
        """Show only rows *accept* returns True for, in addition to the text filter."""
        self.beginResetModel()
        self._accept = accept
        self._rebuild_order()
        self.endResetModel()

    @property
    def total_rows(self) -> int:
        return len(self._rows)

    def source_row(self, row: int) -> int:
        """Position in the original rows of the visible *row*."""
        return self._order[row]

    def visible_row(self, source_row: int) -> int:
        """Visible position of *source_row*, or -1 while it is filtered out."""
        try:
            return self._order.index(source_row)
        except ValueError:
            return -1

    def row_values(self, row: int) -> Row:
        return self._rows[self._order[row]]

    def cell_text(self, row: int, column: int) -> str:
        return self._text(self.row_values(row), column)

    def _text(self, values: Row, column: int) -> str:
        value = values[column] if column < len(values) else None
        formatter = self.columns[column].text
        if formatter is not None:
            return formatter(value)
        return "" if value is None else str(value)

    def _rebuild_order(self) -> None:
        order = list(range(len(self._rows)))
        if self._accept is not None:
            accept = self._accept
            order = [i for i in order if accept(self._rows[i])]
        if self._needle:
            if len(self._search_text) != len(self._rows):
                columns = range(len(self.columns))
                self._search_text = [
                    "\n".join(self._text(row, column) for column in columns).casefold() for row in self._rows
                ]
            texts, needle = self._search_text, self._needle
            order = [i for i in order if needle in texts[i]]
        self._order = order
        self._apply_sort()

    def _apply_sort(self) -> None:
        column, direction = self._sort
        if 0 <= column < len(self.columns):
            rows = self._rows
            self._order.sort(
                key=lambda i: _sort_key(rows[i][column] if column < len(rows[i]) else None),
                reverse=direction is Qt.SortOrder.DescendingOrder,
            )

    # -- Qt model ----------------------------------------------------------

    def rowCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else len(self._order)

    def columnCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if (column, order) == self._sort:
            return
        self.layoutAboutToBeChanged.emit()
        before = self.persistentIndexList()
        sources = [self._order[index.row()] for index in before]
        self._sort = (column, order)
        if column < 0:
            self._rebuild_order()
        else:
            self._apply_sort()
        if before:
            position = {source: row for row, source in enumerate(self._order)}
            after = [self.index(position[source], index.column())
                     for source, index in zip(sources, before, strict=True)]
            self.changePersistentIndexList(before, after)
        self.layoutChanged.emit()

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation is Qt.Orientation.Horizontal and 0 <= section < len(self.columns):
            if role == Qt.ItemDataRole.DisplayRole:
                return self.columns[section].title()
            if role == Qt.ItemDataRole.TextAlignmentRole:
                side = Qt.AlignmentFlag.AlignRight if self.columns[section].numeric else Qt.AlignmentFlag.AlignLeft
                return side | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or index.row() >= len(self._order):
            return None
        column = index.column()
        spec = self.columns[column]
        if role == Qt.ItemDataRole.DisplayRole:
            text = self.cell_text(index.row(), column)
            return text if "\n" not in text else " ".join(text.split())
        if role == Qt.ItemDataRole.ToolTipRole:
            return self.cell_text(index.row(), column)[:MAX_TOOLTIP_CHARS] or None
        if role == Qt.ItemDataRole.TextAlignmentRole and spec.numeric:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.FontRole and spec.mono:
            return self._mono
        if role == Qt.ItemDataRole.ForegroundRole and spec.color is not None:
            values = self.row_values(index.row())
            name = spec.color(values[column] if column < len(values) else None)
            return QColor(getattr(viewer_palette(), name)) if name else None
        return None


class RecordTable(QWidget):
    """A filter field, a row count and a table over :class:`RecordModel`."""

    #: Position in the original rows of the selected record, or -1.
    current_changed = Signal(int)
    activated = Signal(int)

    def __init__(self, columns: Sequence[Column], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.model = RecordModel(columns, self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.filter_bar = QWidget(self)
        self.filter_row = QHBoxLayout(self.filter_bar)
        self.filter_row.setContentsMargins(*insets("md", "sm"))
        self.filter_row.setSpacing(space("md"))
        self.filter_edit = QLineEdit(self.filter_bar)
        self.filter_edit.setClearButtonEnabled(True)
        self.count_label = QLabel(self.filter_bar)
        self.filter_row.addWidget(self.filter_edit, 1)
        self.filter_row.addWidget(self.count_label)
        layout.addWidget(self.filter_bar)

        self.view = QTableView(self)
        self.view.setModel(self.model)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setWordWrap(False)
        self.view.setShowGrid(False)
        self.view.setAlternatingRowColors(True)
        self.view.setTabKeyNavigation(False)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.view.verticalHeader().setDefaultSectionSize(self.view.fontMetrics().height() + space("md"))
        header = self.view.horizontalHeader()
        header.setHighlightSections(False)
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        header.setSortIndicatorClearable(True)
        self.view.setSortingEnabled(True)
        layout.addWidget(self.view, 1)
        self.setFocusProxy(self.view)

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._apply_filter)
        self.filter_edit.textChanged.connect(self._on_filter_text)
        self.view.selectionModel().currentRowChanged.connect(self._on_current_changed)
        self.view.activated.connect(lambda index: self.activated.emit(self.model.source_row(index.row())))

        copy = QAction(self.view)
        copy.setShortcut(QKeySequence(QKeySequence.StandardKey.Copy))
        copy.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        copy.triggered.connect(self.copy_rows)
        self.view.addAction(copy)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._show_menu)

        self.retranslate_ui()
        self.apply_theme()

    # -- content -----------------------------------------------------------

    def set_rows(self, rows: Sequence[Row], columns: Optional[Sequence[Column]] = None) -> None:
        if columns is not None:
            self.view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.model.set_rows(rows, columns)
        self._fit_columns()
        self._update_count()

    def select_source_row(self, source_row: int) -> None:
        row = self.model.visible_row(source_row)
        if row >= 0:
            self.view.selectRow(row)
            self.view.scrollTo(self.model.index(row, 0))

    def set_row_predicate(self, accept: Optional[Callable[[Row], bool]]) -> None:
        self.model.set_row_predicate(accept)
        self._update_count()

    def _fit_columns(self) -> None:
        metrics = self.view.fontMetrics()
        header = self.view.horizontalHeader()
        rows = min(self.model.rowCount(), WIDTH_SAMPLE_ROWS)
        for column, spec in enumerate(self.model.columns):
            longest = max((self.model.cell_text(row, column) for row in range(rows)), key=len, default="")
            width = max(metrics.horizontalAdvance(longest[:200]), metrics.horizontalAdvance(spec.title()) + 16)
            if spec.mono:
                width = int(width * 1.25)
            header.resizeSection(column, spec.width or min(MAX_COLUMN_WIDTH, width + 20))
        self._stretch_column()

    def _stretch_column(self) -> None:
        """Fit the stretching column into the free width, but never squeeze it away."""
        header = self.view.horizontalHeader()
        for column, spec in enumerate(self.model.columns):
            if spec.stretch:
                free = self.view.viewport().width() - header.length() + header.sectionSize(column)
                header.resizeSection(column, max(MIN_STRETCH_WIDTH, free))
                return

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._stretch_column()

    def _on_filter_text(self, text: str) -> None:
        if text:
            self._filter_timer.start()
        else:
            self._apply_filter()

    def _apply_filter(self) -> None:
        self._filter_timer.stop()
        self.model.set_filter(self.filter_edit.text())
        self._update_count()

    def _update_count(self) -> None:
        shown, total = self.model.rowCount(), self.model.total_rows
        self.count_label.setText(f"{shown:,}" if shown == total else f"{shown:,} / {total:,}")

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self.current_changed.emit(self.model.source_row(current.row()) if current.isValid() else -1)

    # -- copying -----------------------------------------------------------

    def rows_as_tsv(self, rows: Sequence[int]) -> str:
        columns = range(len(self.model.columns))
        return "\n".join(
            "\t".join(" ".join(self.model.cell_text(row, column).split()) for column in columns) for row in rows)

    def copy_rows(self) -> None:
        rows = sorted(index.row() for index in self.view.selectionModel().selectedRows())
        if rows:
            QApplication.clipboard().setText(self.rows_as_tsv(rows))

    def _show_menu(self, position: QPoint) -> None:
        index = self.view.indexAt(position)
        if not index.isValid():
            return
        menu = QMenu(self.view)
        text = self.model.cell_text(index.row(), index.column())
        menu.addAction(tr("Copy Cell Value"), lambda: QApplication.clipboard().setText(text))
        menu.addAction(tr("Copy Selection (TSV)"), self.copy_rows)
        menu.exec(self.view.viewport().mapToGlobal(position))
        menu.deleteLater()

    # -- appearance --------------------------------------------------------

    def apply_theme(self) -> None:
        pal = viewer_palette()
        self.filter_bar.setStyleSheet(f"background: {pal.header_bg}; color: {pal.body_fg};")
        self.count_label.setStyleSheet(f"color: {pal.secondary_fg}; font-size: {font_px('caption')}px;")
        self.view.setStyleSheet(
            f"QTableView {{ background: {pal.canvas_bg}; alternate-background-color: {pal.table_alt}; "
            f"color: {pal.body_fg}; border: none; selection-background-color: {pal.accent}; "
            f"selection-color: {pal.on_accent}; }}")
        self.view.viewport().update()

    def retranslate_ui(self) -> None:
        self.filter_edit.setPlaceholderText(tr("Filter rows…"))
        self.filter_edit.setAccessibleName(tr("Filter rows…"))
        self.count_label.setAccessibleName(tr("Rows"))
        self.count_label.setToolTip(safe_tr("Rows: %s", f"{self.model.total_rows:,}"))
        if self.model.columns:
            self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self.model.columns) - 1)
