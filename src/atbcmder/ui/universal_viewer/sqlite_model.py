"""Data-grid model and cell delegate for the SQLite viewer.

``SqliteTableModel`` keeps the raw SQLite values and the immutable identity of every row next
to the display strings, and holds the staged (unsaved) edits of the one table it shows.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterator, Optional, Sequence

from PySide6.QtCore import QItemSelection, QModelIndex, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from shiboken6 import isValid

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import space

from .email_helpers import format_size
from .spreadsheet_panel import VirtualSpreadsheetModel
from .sqlite_query_builder import SortSpec, column_affinity, parse_number
from .sqlite_readonly import ColumnMeta
from .sqlite_writer import RowKey, StagedCellEdit

#: One of ``"null"``, ``"blob"``, ``"number"``, ``"text"``.
CellKindRole = Qt.ItemDataRole.UserRole + 1
DirtyRole = Qt.ItemDataRole.UserRole + 2
#: Foreign-key target table name, only for cells that hold a value.
ForeignKeyRole = Qt.ItemDataRole.UserRole + 3
BlobBadgeRole = Qt.ItemDataRole.UserRole + 4

_INVALID_INDEX = QModelIndex()
_BLOB_TYPES = (bytes, bytearray, memoryview)
_BLOB_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"\xff\xd8\xff", "JPEG"),
    (b"GIF87a", "GIF"),
    (b"GIF89a", "GIF"),
    (b"%PDF-", "PDF"),
    (b"PK\x03\x04", "ZIP"),
    (b"\x1f\x8b", "GZIP"),
)


def format_cell_value(val: Any) -> str:
    """Format SQLite cell value safely for tabular display."""
    if val is None:
        return "NULL"
    if isinstance(val, _BLOB_TYPES):
        return f"<BLOB: {len(val)} B>"
    return str(val)


def blob_format(data: bytes) -> str:
    """Short format name from *data*'s magic number, or ``"BLOB"``."""
    head = bytes(data[:16])
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    return next((name for magic, name in _BLOB_MAGIC if head.startswith(magic)), "BLOB")


def same_value(a: Any, b: Any) -> bool:
    """Equal value *and* storage class: ``1`` and ``1.0`` differ."""
    return type(a) is type(b) and a == b


#: Longer text is edited in the inspector; QLineEdit cuts at 32,767 characters.
MAX_LINE_EDIT_CHARS = 10_000
_LINE_BREAKS = re.compile("[\r\n\x00\u2028\u2029]")


def fits_line_editor(value: Any) -> bool:
    """Whether a one-line editor returns *value* unchanged apart from what the user types."""
    if isinstance(value, _BLOB_TYPES):
        return False
    return not isinstance(value, str) or (
        len(value) <= MAX_LINE_EDIT_CHARS and _LINE_BREAKS.search(value) is None)


def parse_scalar_text(text: str, original: Any, col_type: str = "") -> Any:
    """Value for inline-edited *text*, keeping the original cell's type where it still fits.

    The word ``NULL`` stays text; clearing a cell to NULL is a separate command.
    """
    if isinstance(original, str):
        return text
    if original is None and column_affinity(col_type) in ("TEXT", "BLOB"):
        return text
    number = parse_number(text)
    if number is None:
        return text
    return float(number) if isinstance(original, float) else number


@dataclass(frozen=True)
class SelectionSummary:
    count: int = 0
    numeric_count: int = 0
    sum: float = 0
    avg: Optional[float] = None


class SqliteTableModel(VirtualSpreadsheetModel):
    """Lazily loaded rows of one table, with raw values, row keys, and staged edits."""

    #: Emitted after every change to the staged-edit map.
    staged_changed = Signal()

    def __init__(
        self,
        row_generator: Iterator[Sequence[str]],
        raw_rows: list[tuple[Any, ...]],
        batch_size: int = 500,
        headers: Optional[Sequence[str]] = None,
        parent: Optional[QWidget] = None,
        *,
        table: str = "",
        row_keys: Optional[list[RowKey]] = None,
        columns: Sequence[ColumnMeta] = (),
        foreign_keys: Optional[dict[str, str]] = None,
        sorts: Sequence[SortSpec] = (),
    ) -> None:
        self._raw_rows = raw_rows
        self._row_keys = row_keys if row_keys is not None else []
        self._table = table
        self._columns = {c.name: c for c in columns}
        self._foreign_keys = dict(foreign_keys or {})
        self._sorts = list(sorts)
        self._editing = False
        self._staged: dict[tuple[RowKey, str], StagedCellEdit] = {}
        #: Each step maps the touched cells to their previous staged edit.
        self._undo: list[dict[tuple[RowKey, str], Optional[StagedCellEdit]]] = []
        super().__init__(row_generator, batch_size=batch_size, headers=headers, parent=parent)
        # Duplicate result names (possible in views) cannot address one column.
        self._ambiguous = {name for name, n in Counter(self._headers or []).items() if n > 1}

    # -- raw access ----------------------------------------------------

    @property
    def headers(self) -> list[str]:
        return list(self._headers or [])

    @property
    def raw_rows(self) -> list[tuple[Any, ...]]:
        return self._raw_rows

    def column_name(self, col: int) -> str:
        headers = self._headers or []
        return headers[col] if 0 <= col < len(headers) else ""

    def column_meta(self, col: int) -> Optional[ColumnMeta]:
        return self._columns.get(self.column_name(col))

    def row_key(self, row: int) -> Optional[RowKey]:
        return self._row_keys[row] if 0 <= row < len(self._row_keys) else None

    def original_value(self, row: int, col: int) -> Any:
        if 0 <= row < len(self._raw_rows):
            r = self._raw_rows[row]
            if 0 <= col < len(r):
                return r[col]
        return None

    def staged_edit(self, row: int, col: int) -> Optional[StagedCellEdit]:
        if not self._staged:
            return None
        key = self.row_key(row)
        return None if key is None else self._staged.get((key, self.column_name(col)))

    def raw_value(self, row: int, col: int) -> Any:
        """Current value of a cell: the staged one when edited, else the stored one."""
        edit = self.staged_edit(row, col)
        return self.original_value(row, col) if edit is None else edit.new_value

    def row_values(self, row: int) -> list[Any]:
        return [self.raw_value(row, c) for c in range(self.columnCount())]

    # -- staged edits --------------------------------------------------

    def set_editing_enabled(self, enabled: bool) -> None:
        self._editing = enabled

    @property
    def editing_enabled(self) -> bool:
        return self._editing

    def is_column_locked(self, col: int) -> bool:
        """Key, generated and unidentified columns are never editable."""
        meta = self.column_meta(col)
        return (
            meta is None or bool(meta.pk) or bool(meta.hidden)
            or self.column_name(col) in self._ambiguous
        )

    def can_edit(self, row: int, col: int) -> bool:
        return self._editing and self.row_key(row) is not None and not self.is_column_locked(col)

    @property
    def staged_edits(self) -> list[StagedCellEdit]:
        return list(self._staged.values())

    @property
    def has_staged_edits(self) -> bool:
        return bool(self._staged)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    def stage_edit(self, row: int, col: int, value: Any) -> bool:
        """Stage *value* for one cell; staging the stored value again drops the edit."""
        key = self.row_key(row)
        if key is None or not self.can_edit(row, col):
            return False
        if isinstance(value, (bytearray, memoryview)):
            value = bytes(value)
        name = self.column_name(col)
        slot = (key, name)
        previous = self._staged.get(slot)
        original = self.original_value(row, col)
        if same_value(value, original if previous is None else previous.new_value):
            return False
        if same_value(value, original):
            del self._staged[slot]
        else:
            self._staged[slot] = StagedCellEdit(self._table, key, name, original, value)
        self._undo.append({slot: previous})
        self._notify(row, col)
        return True

    def restore_staged(self, edits: Sequence[StagedCellEdit]) -> None:
        """Adopt edits staged on a previous model of the same table."""
        for edit in edits:
            self._staged[(edit.row_key, edit.col_name)] = edit

    def undo(self) -> bool:
        """Revert the last staging step."""
        if not self._undo:
            return False
        for slot, previous in self._undo.pop().items():
            if previous is None:
                self._staged.pop(slot, None)
            else:
                self._staged[slot] = previous
        self._notify()
        return True

    def discard_staged(self) -> None:
        if not self._staged and not self._undo:
            return
        self._staged.clear()
        self._undo.clear()
        self._notify()

    def _notify(self, row: int = -1, col: int = -1) -> None:
        if self.rowCount() and self.columnCount():
            if row >= 0:
                first = last = self.index(row, col)
            else:
                first = self.index(0, 0)
                last = self.index(self.rowCount() - 1, self.columnCount() - 1)
            self.dataChanged.emit(first, last)
        self.staged_changed.emit()

    # -- Qt model ------------------------------------------------------

    def set_sorts(self, sorts: Sequence[SortSpec]) -> None:
        self._sorts = list(sorts)
        if self.columnCount():
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        text = super().headerData(section, orientation, role)
        if orientation != Qt.Orientation.Horizontal or role != Qt.ItemDataRole.DisplayRole:
            return text
        for i, sort in enumerate(self._sorts, 1):
            if sort.column == self.column_name(section):
                arrow = "▲" if sort.ascending else "▼"
                return f"{text} {arrow}{i}" if len(self._sorts) > 1 else f"{text} {arrow}"
        return text

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and self.can_edit(index.row(), index.column()) and fits_line_editor(
            self.raw_value(index.row(), index.column())
        ):
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or index.row() >= self.rowCount():
            return None
        row, col = index.row(), index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            edit = self.staged_edit(row, col)
            return super().data(index, role) if edit is None else format_cell_value(edit.new_value)
        if role == DirtyRole:
            return self.staged_edit(row, col) is not None
        if role not in (
            Qt.ItemDataRole.EditRole, Qt.ItemDataRole.TextAlignmentRole, Qt.ItemDataRole.ToolTipRole,
            CellKindRole, ForeignKeyRole, BlobBadgeRole,
        ):
            return super().data(index, role)
        value = self.raw_value(row, col)
        if role == Qt.ItemDataRole.EditRole:
            return "" if value is None else format_cell_value(value)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if isinstance(value, (int, float)) else Qt.AlignmentFlag.AlignLeft
            return side | Qt.AlignmentFlag.AlignVCenter
        if role == CellKindRole:
            if value is None:
                return "null"
            if isinstance(value, _BLOB_TYPES):
                return "blob"
            return "number" if isinstance(value, (int, float)) else "text"
        if role == BlobBadgeRole:
            return f"{blob_format(value)} · {format_size(len(value))}" if isinstance(value, _BLOB_TYPES) else None
        target = self._foreign_keys.get(self.column_name(col)) if value is not None else None
        if role == ForeignKeyRole:
            return target
        edit = self.staged_edit(row, col)
        if edit is not None:
            return (
                f"{tr('Unsaved Changes')}\n{_clip(format_cell_value(edit.original_value))}"
                f" → {_clip(format_cell_value(value))}")
        if target:
            return safe_tr("References \"%s\". ⌘-click or Ctrl-click to open the row.", target)
        text = format_cell_value(value)
        return _clip(text) if len(text) > 25 or "\n" in text else None

    def setData(self, index: QModelIndex, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        row, col = index.row(), index.column()
        if isinstance(value, str):
            meta = self.column_meta(col)
            value = parse_scalar_text(value, self.original_value(row, col), meta.col_type if meta else "")
        return self.stage_edit(row, col, value)

    def selection_summary(self, selection: QItemSelection) -> SelectionSummary:
        """Count, sum and average of the selected cells."""
        count = numeric = 0
        total: float = 0
        for cells in selection:
            for row in range(cells.top(), cells.bottom() + 1):
                for col in range(cells.left(), cells.right() + 1):
                    count += 1
                    value = self.raw_value(row, col)
                    if isinstance(value, (int, float)):
                        numeric += 1
                        total += value
        return SelectionSummary(count, numeric, total, total / numeric if numeric else None)

    def close(self) -> None:
        super().close()
        self._raw_rows.clear()
        self._row_keys.clear()
        self._staged.clear()
        self._undo.clear()


def _clip(text: str, limit: int = 1000) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


class SqliteCellDelegate(QStyledItemDelegate):
    """Draws NULL pills, BLOB badges, foreign-key links, and unsaved-change marks."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._open_editor: Optional[QLineEdit] = None

    def commit_open_editor(self) -> None:
        """Stage the text of an inline editor that is still open."""
        editor = self._open_editor
        self._open_editor = None
        if editor is not None and isValid(editor):
            self.commitData.emit(editor)
            self.closeEditor.emit(editor, QStyledItemDelegate.EndEditHint.NoHint)

    def destroyEditor(self, editor: QWidget, index: QModelIndex) -> None:
        if editor is self._open_editor:
            self._open_editor = None
        super().destroyEditor(editor, index)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        kind = index.data(CellKindRole)
        dirty = bool(index.data(DirtyRole))
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        tokens = ThemeManager.instance().tokens()
        plain = ""
        pill = "NULL" if kind == "null" else index.data(BlobBadgeRole) if kind == "blob" else None
        if pill is not None:
            opt.text = ""
        elif dirty and not selected:
            plain, opt.text = opt.text, ""  # drawn over the tint below
        elif index.data(ForeignKeyRole) and opt.state & QStyle.StateFlag.State_MouseOver:
            opt.font.setUnderline(True)
            if not selected:
                opt.palette.setColor(QPalette.ColorRole.Text, QColor(tokens.accent))
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if dirty and not selected:
            # Style sheets ignore the option's background brush, so tint the cell here.
            painter.fillRect(opt.rect, QColor(tokens.marked))
        if plain:
            painter.save()
            painter.setFont(opt.font)
            painter.setPen(QColor(tokens.marked_text))
            rect = opt.rect.adjusted(space("sm"), 0, -space("sm"), 0)
            painter.drawText(rect, opt.displayAlignment, painter.fontMetrics().elidedText(
                plain.replace("\n", " "), Qt.TextElideMode.ElideRight, max(rect.width(), 0)))
            painter.restore()
        if pill is not None:
            self._paint_pill(painter, opt, pill, tokens.pill_bg, tokens.pill_fg, italic=kind == "null")
        if dirty:
            self._paint_dot(painter, opt.rect, tokens.marked_border)

    @staticmethod
    def _paint_pill(
        painter: QPainter, opt: QStyleOptionViewItem, text: str, bg: str, fg: str, *, italic: bool
    ) -> None:
        painter.save()
        font = opt.font
        font.setItalic(italic)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        height = min(metrics.height() + space("xxs"), opt.rect.height() - space("xxs"))
        width = min(metrics.horizontalAdvance(text) + 2 * space("sm"), opt.rect.width() - space("xs"))
        rect = QRect(opt.rect.left() + space("xxs"), 0, max(width, 0), max(height, 0))
        rect.moveTop(opt.rect.center().y() - rect.height() // 2)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(QRectF(rect), height / 2, height / 2)
        painter.setPen(QColor(fg))
        shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(width - 2 * space("xs"), 0))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, shown)
        painter.restore()

    @staticmethod
    def _paint_dot(painter: QPainter, cell: QRect, color: str) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        size = space("sm")
        painter.drawEllipse(cell.right() - size - 1, cell.top() + 2, size, size)
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        if index.data(CellKindRole) in ("null", "blob"):
            size.setWidth(size.width() + 2 * space("sm"))
        return size

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex) -> QWidget:
        editor = QLineEdit(parent)
        editor.setFrame(False)
        editor.setAccessibleName(tr("Value"))
        if index.data(CellKindRole) == "null":
            editor.setPlaceholderText("NULL")
        self._open_editor = editor
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        if isinstance(editor, QLineEdit):
            editor.setText(index.data(Qt.ItemDataRole.EditRole))
            editor.setModified(False)

    def setModelData(self, editor: QWidget, model: Any, index: QModelIndex) -> None:
        # An untouched editor must not turn NULL into "" or reformat a number.
        if isinstance(editor, QLineEdit) and editor.isModified():
            model.setData(index, editor.text(), Qt.ItemDataRole.EditRole)
