"""ArrayPanel — NumPy arrays: header, statistics and a paged table of their values."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space

from .array_reader import ArrayInfo, ArrayStats, array_stats, list_arrays, open_array, table_slice
from .fact_card import Badge, CardArea, Fact
from .panel_job import JobContext, PanelJobSlot
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, ViewerFileError, format_size
from .viewer_palette import ViewerPalette

if TYPE_CHECKING:
    import numpy as np

Index = QModelIndex | QPersistentModelIndex
_ROOT = QModelIndex()

#: Rows and columns of one page; the page boxes reach the rest.
PAGE_ROWS = 100_000
PAGE_COLUMNS = 1_000


def shape_text(shape: object) -> str:
    return " × ".join(f"{n:,}" for n in shape) if isinstance(shape, tuple) and shape else "1"


@dataclass
class _Document:
    arrays: list[ArrayInfo]
    filepath: str
    current: int = 0
    array: Optional["np.ndarray"] = None
    problem: str = ""
    stats: Optional[ArrayStats] = None
    leading: list[int] = field(default_factory=list)


class ArrayTableModel(QAbstractTableModel):
    """Formats only the cells on screen; the array usually stays on disk."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._data: Any = None
        self._fields: tuple[str, ...] = ()
        self._row0 = self._column0 = 0

    def set_array(self, data: Any, row0: int = 0, column0: int = 0) -> None:
        self.beginResetModel()
        self._data = data
        self._fields = (data.dtype.names or ()) if data is not None and data.shape[1] == 1 else ()
        self._row0, self._column0 = row0, column0
        self.endResetModel()

    def _total_columns(self) -> int:
        return len(self._fields) or int(self._data.shape[1])

    def rowCount(self, parent: Index = _ROOT) -> int:
        if parent.isValid() or self._data is None:
            return 0
        return max(0, min(PAGE_ROWS, int(self._data.shape[0]) - self._row0))

    def columnCount(self, parent: Index = _ROOT) -> int:
        if parent.isValid() or self._data is None:
            return 0
        return max(0, min(PAGE_COLUMNS, self._total_columns() - self._column0))

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation is Qt.Orientation.Vertical:
            return str(self._row0 + section)
        column = self._column0 + section
        return self._fields[column] if self._fields else str(column)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or self._data is None:
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        row, column = self._row0 + index.row(), self._column0 + index.column()
        value = self._data[row, 0][self._fields[column]] if self._fields else self._data[row, column]
        return format_value(value)


def format_value(value: Any) -> str:
    item = getattr(value, "item", None)
    if callable(item) and getattr(value, "ndim", 0) == 0 and getattr(value, "dtype", None) is not None:
        if value.dtype.kind in "mM":
            return str(value)
        value = item()
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, complex):
        return f"{value:.6g}"
    text = str(value)
    return text if len(text) <= 200 else text[:200] + "…"


class ArrayPanel(StructuredPanel):
    """Arrays are mapped, never unpickled; object arrays are refused with an explanation."""

    SUPPORTED_EXTENSIONS = frozenset({".npy", ".npz"})
    REQUIRED_PACKAGES = ["numpy"]

    def build_ui(self, content: QWidget) -> None:
        self._array_job = PanelJobSlot(self)
        self._stats_job = PanelJobSlot(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, content)
        layout.addWidget(self.splitter)
        self.members = RecordTable([
            Column(lambda: tr("Name"), stretch=True),
            Column(lambda: tr("Shape"), text=shape_text),
            Column(lambda: tr("Type")),
            Column(lambda: tr("Size"), text=lambda value: format_size(value or 0), numeric=True),
        ], self.splitter)
        self.members.current_changed.connect(self._select_member)

        right = QSplitter(Qt.Orientation.Vertical, self.splitter)
        self.cards = CardArea(1, right)
        grid = QWidget(right)
        grid_layout = QVBoxLayout(grid)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setSpacing(0)
        self.controls = QWidget(grid)
        self.controls_row = QHBoxLayout(self.controls)
        self.controls_row.setContentsMargins(*insets("md", "sm"))
        self.controls_row.setSpacing(space("sm"))
        self.slice_label = QLabel(self.controls)
        self.controls_row.addWidget(self.slice_label)
        self.slice_boxes: list[QSpinBox] = []
        self.controls_row.addStretch(1)
        self.row_label, self.row_page = QLabel(self.controls), self._page_box()
        self.column_label, self.column_page = QLabel(self.controls), self._page_box()
        for widget in (self.row_label, self.row_page, self.column_label, self.column_page):
            self.controls_row.addWidget(widget)
        grid_layout.addWidget(self.controls)
        self.model = ArrayTableModel(self)
        self.table_view = QTableView(grid)
        self.table_view.setModel(self.model)
        self.table_view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table_view.setWordWrap(False)
        self.table_view.horizontalHeader().setDefaultSectionSize(
            self.table_view.fontMetrics().horizontalAdvance("-0.000123456") + space("xl"))
        grid_layout.addWidget(self.table_view, 1)
        right.setStretchFactor(1, 1)
        right.setSizes([190, 400])
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([280, 600])

    def _page_box(self) -> QSpinBox:
        box = QSpinBox(self.controls)
        box.setMinimum(1)
        box.valueChanged.connect(self._show_page)
        return box

    # -- loading -----------------------------------------------------------

    @property
    def is_loading(self) -> bool:
        return self._job.is_running or self._array_job.is_running or self._stats_job.is_running

    def read_file(self, ctx: JobContext, filepath: str) -> _Document:
        document = _Document(list_arrays(filepath, ctx), filepath)
        if not document.arrays:
            raise ViewerFileError(tr("This archive contains no arrays."))
        self._open_current(document)
        return document

    @staticmethod
    def _open_current(document: _Document) -> _Document:
        document.array, document.problem, document.stats = None, "", None
        info = document.arrays[document.current]
        document.leading = [0] * max(0, len(info.shape) - 2)
        try:
            document.array = open_array(document.filepath, info)
        except ViewerFileError as exc:
            document.problem = str(exc)
        return document

    def show_result(self, result: _Document) -> None:
        self.members.setVisible(len(result.arrays) > 1)
        if self.members.model.total_rows != len(result.arrays):
            self.members.set_rows([(a.name, a.shape, a.dtype or "?", a.nbytes) for a in result.arrays])
            self.members.select_source_row(result.current)
        self._show_array(result)

    def _select_member(self, position: int) -> None:
        document: Optional[_Document] = self._result
        if document is None or position < 0 or position == document.current:
            return
        self._stats_job.cancel()
        self.model.set_array(None)
        document.current = position
        self._array_job.start(lambda _ctx: self._open_current(document), on_done=self._show_array)

    def _show_array(self, document: _Document) -> None:
        self.show_banner(document.problem)
        self._show_card(document)
        array = document.array
        self._build_slice_boxes(array, document.leading)
        rows, columns = self._plane_shape(array)
        for label, box, pages in (
            (self.row_label, self.row_page, -(-rows // PAGE_ROWS)),
            (self.column_label, self.column_page, -(-columns // PAGE_COLUMNS)),
        ):
            box.blockSignals(True)
            box.setMaximum(max(1, pages))
            box.setValue(1)
            box.setSuffix(f" / {pages:,}")
            box.blockSignals(False)
            label.setVisible(pages > 1)
            box.setVisible(pages > 1)
        self.controls.setVisible(bool(self.slice_boxes) or rows > PAGE_ROWS or columns > PAGE_COLUMNS)
        self._show_page()
        if array is not None and document.stats is None:
            self._stats_job.start(lambda _ctx: array_stats(array), on_done=self._show_stats)

    @staticmethod
    def _plane_shape(array: Any) -> tuple[int, int]:
        if array is None:
            return (0, 0)
        if array.ndim < 2:
            return (int(array.size), 1)
        return (int(array.shape[-2]), int(array.shape[-1]))

    def _build_slice_boxes(self, array: Any, leading: list[int]) -> None:
        for box in self.slice_boxes:
            self.controls_row.removeWidget(box)
            box.hide()
            box.deleteLater()
        self.slice_boxes = []
        self.slice_label.setVisible(bool(leading) and array is not None)
        if array is None:
            return
        for axis, value in enumerate(leading):
            box = QSpinBox(self.controls)
            box.setRange(0, max(0, int(array.shape[axis]) - 1))
            box.setValue(value)
            box.setToolTip(safe_tr("Index along axis %d", axis))
            box.setAccessibleName(safe_tr("Index along axis %d", axis))
            box.valueChanged.connect(lambda index, axis=axis: self._set_leading(axis, index))
            self.controls_row.insertWidget(1 + axis, box)
            self.slice_boxes.append(box)

    def _set_leading(self, axis: int, index: int) -> None:
        if self._result is not None:
            self._result.leading[axis] = index
            self._show_page()

    def _show_page(self, _page: int = 0) -> None:
        document: Optional[_Document] = self._result
        if document is None or document.array is None or 0 in document.array.shape:
            self.model.set_array(None)
            return
        plane = table_slice(document.array, tuple(document.leading))
        self.model.set_array(
            plane, (self.row_page.value() - 1) * PAGE_ROWS, (self.column_page.value() - 1) * PAGE_COLUMNS)

    def _show_stats(self, stats: Optional[ArrayStats]) -> None:
        if self._result is not None:
            self._result.stats = stats
            self._show_card(self._result)

    def _show_card(self, document: _Document) -> None:
        info = document.arrays[document.current]
        facts = [
            Fact(tr("Shape"), shape_text(info.shape) if info.dtype else ""),
            Fact(tr("Type"), info.dtype),
            Fact(tr("Dimensions"), str(len(info.shape)) if info.dtype else ""),
            Fact(tr("Memory order"), "" if not info.dtype else "Fortran" if info.fortran else "C"),
            Fact(tr("Size"), f"{format_size(info.nbytes)} ({info.nbytes:,} B)"),
        ]
        stats = document.stats
        if stats is not None:
            facts += [
                Fact(tr("Minimum"), "" if stats.minimum is None else format_value(stats.minimum)),
                Fact(tr("Maximum"), "" if stats.maximum is None else format_value(stats.maximum)),
                Fact(tr("Mean"), "" if stats.mean is None else format_value(stats.mean)),
                Fact(tr("Standard deviation"), "" if stats.std is None else format_value(stats.std)),
                Fact("NaN", f"{stats.nan:,}" if stats.nan else ""),
                Fact("Inf", f"{stats.infinite:,}" if stats.infinite else ""),
            ]
        badges = [Badge(tr("Statistics from a sample"))] if stats is not None and stats.sampled else []
        self.cards.set_card(0, info.name or os.path.basename(document.filepath), facts, badges)

    def clear_content(self) -> None:
        self._array_job.cancel()
        self._stats_job.cancel()
        self.model.set_array(None)  # drops the mapping, so the file can be deleted
        self.members.set_rows([])
        self._build_slice_boxes(None, [])
        self.cards.clear_cards()

    # -- appearance --------------------------------------------------------

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.members.apply_theme()
        self.cards.apply_palette(pal)
        self.controls.setStyleSheet(f"background: {pal.header_bg}; color: {pal.body_fg};")
        self.table_view.setStyleSheet(
            f"QTableView {{ background: {pal.canvas_bg}; color: {pal.body_fg}; border: none; "
            f"gridline-color: {pal.row_border}; selection-background-color: {pal.accent}; "
            f"selection-color: {pal.on_accent}; }}")

    def retranslate_ui(self) -> None:
        self.slice_label.setText(tr("Slice:"))
        self.row_label.setText(tr("Rows"))
        self.column_label.setText(tr("Columns"))
        self.row_page.setAccessibleName(tr("Rows"))
        self.column_page.setAccessibleName(tr("Columns"))
        self.members.retranslate_ui()
        super().retranslate_ui()
