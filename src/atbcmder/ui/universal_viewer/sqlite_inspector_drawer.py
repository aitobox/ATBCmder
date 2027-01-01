"""Docked inspector of the SQLite viewer: the current row, the current cell, and column statistics."""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space

from .email_helpers import format_size
from .highlighter_pygments import PygmentsHighlighter
from .sqlite_column_stats import ColumnStatsRunnable, ColumnStatsWidget
from .sqlite_inspector import TimestampDecoder, format_hex_dump, try_format_json
from .sqlite_model import (
    SqliteTableModel,
    blob_format,
    fits_line_editor,
    format_cell_value,
    parse_scalar_text,
)
from .sqlite_query_builder import parse_number
from .sqlite_readonly import ColumnMeta

_log = logging.getLogger(__name__)

#: The drawer follows the selection, so longer text is cut and then not editable here.
MAX_TEXT_CHARS = 1_000_000
MAX_JSON_CHARS = 2_000_000
MAX_JSON_TREE_ITEMS = 5_000
MAX_REPLACE_BLOB_BYTES = 50 * 1024 * 1024

TAB_ROW, TAB_CELL, TAB_STATS = 0, 1, 2
_VIEW_TEXT, _VIEW_JSON, _VIEW_IMAGE, _VIEW_HEX = range(4)
_TYPES = ("TEXT", "INTEGER", "REAL")
_BYTES = (bytes, bytearray, memoryview)


def value_type_name(value: Any) -> str:
    """SQLite storage class of a raw cell value."""
    if value is None:
        return "NULL"
    if isinstance(value, _BYTES):
        return "BLOB"
    if isinstance(value, int):
        return "INTEGER"
    return "REAL" if isinstance(value, float) else "TEXT"


def json_error(text: str) -> Optional[str]:
    """Why *text*, which starts like a JSON object or array, is not valid JSON."""
    if text.lstrip()[:1] not in ("{", "["):
        return None
    try:
        json.loads(text)
    except (ValueError, RecursionError) as exc:
        return str(exc)
    return None


class RowCellInspectorDrawer(QWidget):
    """Follows the grid selection.

    Edits are only requested (``edit_requested``); the host stages them, so the drawer
    never writes and shows whatever the model holds afterwards.
    """

    edit_requested = Signal(int, int, object)  # (row, column, new value)
    fk_requested = Signal(int, int)  # (row, column)
    filter_requested = Signal(object)  # FilterCondition
    pop_out_requested = Signal(str, object)  # (column name, value)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RowCellInspectorDrawer")
        #: Builds the statistics job for a column, or None when there is nothing to query.
        self.stats_job_factory: Callable[[str], Optional[ColumnStatsRunnable]] = lambda _column: None
        self._headers: list[str] = []
        self._metas: list[Optional[ColumnMeta]] = []
        self._values: list[Any] = []
        self._editable: list[bool] = []
        self._foreign_keys: dict[str, str] = {}
        self._row = -1
        self._col = -1
        self._stats_column: Optional[str] = None
        self._filling = False
        self._clipped = False
        #: Line break of the shown text; the editor itself only knows "\n".
        self._newline = "\n"
        self._setup_ui()
        self.retranslate_ui()
        self.clear()

    # -- construction --------------------------------------------------

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs)
        self.tabs.addTab(self._build_row_tab(), "")
        self.tabs.addTab(self._build_cell_tab(), "")
        self.stats_widget = ColumnStatsWidget(self.tabs)
        self.stats_widget.filter_requested.connect(self.filter_requested)
        self.tabs.addTab(self.stats_widget, "")
        self.tabs.currentChanged.connect(self._refresh_current_tab)

    def _build_row_tab(self) -> QWidget:
        page = QWidget(self.tabs)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(*insets("xs"))
        layout.setSpacing(space("xs"))
        self.row_form = QTableWidget(0, 3, page)
        self.row_form.verticalHeader().hide()
        self.row_form.setAlternatingRowColors(True)
        self.row_form.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        header = self.row_form.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.row_form.itemChanged.connect(self._on_form_item_changed)
        self.row_form.currentCellChanged.connect(self._on_form_row_changed)
        layout.addWidget(self.row_form, 1)
        self.btn_form_null = QPushButton(page)
        self.btn_form_null.clicked.connect(self._set_form_row_null)
        layout.addWidget(self.btn_form_null, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    def _build_cell_tab(self) -> QWidget:
        page = QWidget(self.tabs)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(*insets("xs"))
        layout.setSpacing(space("xs"))
        self.cell_label = QLabel(page)
        self.cell_label.setWordWrap(True)
        self.cell_label.setTextFormat(Qt.TextFormat.PlainText)
        self.cell_label.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.cell_label)
        self.timestamp_label = QLabel(page)
        self.timestamp_label.setWordWrap(True)
        self.timestamp_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.timestamp_label)

        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.views = QTabWidget(page)
        layout.addWidget(self.views, 1)

        text_page = QWidget(self.views)
        text_layout = QVBoxLayout(text_page)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(space("xs"))
        self.text_edit = QPlainTextEdit(text_page)
        self.text_edit.setFont(mono)
        self.text_edit.setReadOnly(True)
        self.text_edit.textChanged.connect(self._on_text_changed)
        text_layout.addWidget(self.text_edit, 1)
        text_footer = QHBoxLayout()
        self.size_label = QLabel(text_page)
        self.wrap_check = QCheckBox(text_page)
        self.wrap_check.setChecked(True)
        self.wrap_check.toggled.connect(self._on_wrap_toggled)
        text_footer.addWidget(self.size_label, 1)
        text_footer.addWidget(self.wrap_check)
        text_layout.addLayout(text_footer)
        self.views.addTab(text_page, "")

        json_page = QWidget(self.views)
        json_layout = QVBoxLayout(json_page)
        json_layout.setContentsMargins(0, 0, 0, 0)
        json_layout.setSpacing(space("xs"))
        self.json_edit = QPlainTextEdit(json_page)
        self.json_edit.setReadOnly(True)
        self.json_edit.setFont(mono)
        self._json_highlighter = PygmentsHighlighter(self.json_edit.document())
        self._json_highlighter.set_theme(ThemeManager.instance().is_dark())
        self._json_highlighter.set_language("json")
        self.json_tree = QTreeWidget(json_page)
        self.json_tree.setColumnCount(2)
        self.json_tree.hide()
        self.tree_check = QCheckBox(json_page)
        self.tree_check.toggled.connect(self._on_tree_toggled)
        for widget in (self.json_edit, self.json_tree):
            json_layout.addWidget(widget, 1)
        json_layout.addWidget(self.tree_check)
        self.views.addTab(json_page, "")

        self.image_label = QLabel(self.views)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(1, 1)
        self.views.addTab(self.image_label, "")

        self.hex_edit = QPlainTextEdit(self.views)
        self.hex_edit.setReadOnly(True)
        self.hex_edit.setFont(mono)
        self.hex_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.views.addTab(self.hex_edit, "")
        self.views.currentChanged.connect(self._fill_hex_if_visible)

        actions = QHBoxLayout()
        self.btn_copy = QPushButton(page)
        self.btn_copy.clicked.connect(self.copy_value)
        self.btn_pop_out = QPushButton(page)
        self.btn_pop_out.clicked.connect(self._pop_out)
        self.btn_save_blob = QPushButton(page)
        self.btn_save_blob.clicked.connect(self._save_blob_dialog)
        for button in (self.btn_copy, self.btn_pop_out, self.btn_save_blob):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.edit_controls = QWidget(page)
        controls = QVBoxLayout(self.edit_controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(space("xs"))
        first = QHBoxLayout()
        self.type_label = QLabel(self.edit_controls)
        self.type_combo = QComboBox(self.edit_controls)
        self.type_combo.addItems(_TYPES)
        self.type_combo.currentIndexChanged.connect(self._validate_edit)
        self.type_label.setBuddy(self.type_combo)
        self.btn_apply = QPushButton(self.edit_controls)
        self.btn_apply.clicked.connect(self.apply_edit)
        for widget in (self.type_label, self.type_combo, self.btn_apply):
            first.addWidget(widget)
        first.addStretch(1)
        controls.addLayout(first)
        second = QHBoxLayout()
        self.btn_set_null = QPushButton(self.edit_controls)
        self.btn_set_null.clicked.connect(lambda: self._request_edit(self._col, None))
        self.btn_replace_blob = QPushButton(self.edit_controls)
        self.btn_replace_blob.clicked.connect(self._replace_blob_dialog)
        for widget in (self.btn_set_null, self.btn_replace_blob):
            second.addWidget(widget)
        second.addStretch(1)
        controls.addLayout(second)
        self.validation_label = QLabel(self.edit_controls)
        self.validation_label.setWordWrap(True)
        self.validation_label.setTextFormat(Qt.TextFormat.PlainText)
        controls.addWidget(self.validation_label)
        layout.addWidget(self.edit_controls)
        return page

    # -- content -------------------------------------------------------

    def clear(self) -> None:
        self._show([], [], [], [], -1, -1, {})

    def show_model_cell(
        self, model: SqliteTableModel, row: int, col: int, foreign_keys: dict[str, str]
    ) -> None:
        """Show a grid cell, with edit controls where the model allows editing."""
        count = model.columnCount()
        self._show(
            model.headers, [model.column_meta(c) for c in range(count)], model.row_values(row),
            [model.can_edit(row, c) for c in range(count)], row, col, foreign_keys)

    def show_result_cell(self, headers: Sequence[str], values: Sequence[Any], col: int) -> None:
        """Show a SQL Console result row; results are never editable."""
        count = len(values)
        self._show(list(headers), [None] * count, list(values), [False] * count, -1, col, {})

    def _show(
        self, headers: list[str], metas: list[Optional[ColumnMeta]], values: list[Any],
        editable: list[bool], row: int, col: int, foreign_keys: dict[str, str],
    ) -> None:
        self._headers, self._metas, self._values = headers, metas, values
        self._editable, self._row, self._col = editable, row, col
        self._foreign_keys = foreign_keys
        # Hidden drawers stay cheap: showEvent fills them.
        if self.isVisible():
            self._refresh_current_tab()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._refresh_current_tab()

    def invalidate_stats(self) -> None:
        """Filters or data changed, so computed statistics no longer apply."""
        self._stats_column = None
        self.stats_widget.clear()

    def _refresh_current_tab(self, *_args: object) -> None:
        tab = self.tabs.currentIndex()
        if tab == TAB_ROW:
            self._fill_row_form()
        elif tab == TAB_CELL:
            self._fill_cell()
        else:
            self._fill_stats()

    def _current_column(self) -> str:
        return self._headers[self._col] if 0 <= self._col < len(self._headers) else ""

    def _current_value(self) -> Any:
        return self._values[self._col] if 0 <= self._col < len(self._values) else None

    def _can_edit(self, col: int) -> bool:
        return 0 <= col < len(self._editable) and self._editable[col]

    def _request_edit(self, col: int, value: Any) -> None:
        if self._can_edit(col):
            self.edit_requested.emit(self._row, col, value)

    # -- row form ------------------------------------------------------

    def _fill_row_form(self) -> None:
        self._filling = True
        try:
            form = self.row_form
            for r in range(form.rowCount()):  # release the old jump buttons
                form.removeCellWidget(r, 2)
            form.setRowCount(len(self._values))
            for c, value in enumerate(self._values):
                meta = self._metas[c]
                name = self._headers[c] if c < len(self._headers) else ""
                badges = ["PK"] if meta is not None and meta.pk else []
                target = self._foreign_keys.get(name)
                if target:
                    badges.append("FK")
                field = QTableWidgetItem(f"{name}  [{', '.join(badges)}]" if badges else name)
                field.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if meta is not None:
                    field.setToolTip(meta.col_type)
                text = format_cell_value(value)
                clipped = len(text) > MAX_TEXT_CHARS // 100
                item = QTableWidgetItem(text[:MAX_TEXT_CHARS // 100] + "…" if clipped else text)
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                if self._can_edit(c) and not clipped and fits_line_editor(value):
                    flags |= Qt.ItemFlag.ItemIsEditable
                item.setFlags(flags)
                if value is None:
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
                form.setItem(c, 0, field)
                form.setItem(c, 1, item)
                if target and value is not None:
                    jump = QToolButton(form)
                    jump.setText("→")
                    jump.setToolTip(safe_tr("Go to the \"%s\" row this refers to", target))
                    jump.setAccessibleName(jump.toolTip())
                    jump.clicked.connect(
                        lambda _checked=False, col=c: self.fk_requested.emit(self._row, col))
                    form.setCellWidget(c, 2, jump)
            if 0 <= self._col < form.rowCount():
                form.setCurrentCell(self._col, 1)
        finally:
            self._filling = False
        self._on_form_row_changed(self.row_form.currentRow())

    def _on_form_item_changed(self, item: QTableWidgetItem) -> None:
        if self._filling or item.column() != 1:
            return
        col = item.row()
        meta = self._metas[col]
        value = parse_scalar_text(item.text(), self._values[col], meta.col_type if meta else "")
        self._request_edit(col, value)

    def _on_form_row_changed(self, row: int, *_args: int) -> None:
        self.btn_form_null.setVisible(any(self._editable))
        self.btn_form_null.setEnabled(self._can_edit(row) and self._values[row] is not None)

    def _set_form_row_null(self) -> None:
        self._request_edit(self.row_form.currentRow(), None)

    # -- cell ----------------------------------------------------------

    def _fill_cell(self) -> None:
        value = self._current_value()
        name = self._current_column()
        has_cell = bool(name)
        raw = bytes(value) if isinstance(value, _BYTES) else None
        kind = value_type_name(value)
        if raw is not None:
            fmt = blob_format(raw)
            kind = f"BLOB · {format_size(len(raw))}" + (f" · {fmt}" if fmt != "BLOB" else "")
        self.cell_label.setText(f"{name}  •  {kind}" if has_cell else tr("No cell selected"))

        stamp = TimestampDecoder.decode(value)
        self.timestamp_label.setVisible(stamp is not None)
        if stamp is not None:
            self.timestamp_label.setText(f"Unix: {stamp.local}\nUTC: {stamp.utc}")

        text = raw[:MAX_TEXT_CHARS].decode("utf-8", "replace") if raw is not None else (
            "" if value is None else str(value))
        self._clipped = len(text) > MAX_TEXT_CHARS or (raw is not None and len(raw) > MAX_TEXT_CHARS)
        editable = self._can_edit(self._col)
        self._filling = True
        try:
            self.text_edit.setPlainText(text[:MAX_TEXT_CHARS])
            self.text_edit.setPlaceholderText("NULL" if has_cell and value is None else "")
            shown = self.text_edit.toPlainText()
            self._newline = "\r\n" if "\r\n" in text else "\n"
            # Mixed line breaks or control characters would be altered by saving any edit.
            exact = shown.replace("\n", self._newline) == text
            self.text_edit.setReadOnly(not editable or raw is not None or self._clipped or not exact)
            self.type_combo.setCurrentText(self._default_type(value))
        finally:
            self._filling = False
        size = len(raw) if raw is not None else len(text.encode("utf-8", "surrogatepass"))
        label = safe_tr("%s characters, %s bytes", f"{len(text):,}", f"{size:,}")
        self.size_label.setText(f"{label} …" if self._clipped else label)

        pretty = try_format_json(value) if size <= MAX_JSON_CHARS else None
        self.views.setTabVisible(_VIEW_JSON, pretty is not None)
        self.json_edit.setPlainText(pretty or "")
        self.json_tree.clear()
        if pretty is not None:
            self._fill_json_tree()
        pixmap = QPixmap()
        is_image = raw is not None and pixmap.loadFromData(raw)
        self.views.setTabVisible(_VIEW_IMAGE, is_image)
        if is_image:
            limit = 480
            if max(pixmap.width(), pixmap.height()) > limit:
                pixmap = pixmap.scaled(
                    limit, limit, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)
            self.image_label.setPixmap(pixmap)
        else:
            self.image_label.clear()
        self.views.setTabVisible(_VIEW_HEX, raw is not None)
        self.hex_edit.clear()
        self.views.setCurrentIndex(
            _VIEW_IMAGE if is_image else _VIEW_JSON if pretty is not None and not editable
            else _VIEW_HEX if raw is not None and blob_format(raw) != "BLOB" else _VIEW_TEXT)
        self._fill_hex_if_visible()

        for button in (self.btn_copy, self.btn_pop_out):
            button.setEnabled(has_cell)
        self.btn_save_blob.setEnabled(has_cell and value is not None)
        self.edit_controls.setVisible(editable)
        self.btn_set_null.setEnabled(value is not None)
        self._validate_edit()

    def _default_type(self, value: Any) -> str:
        kind = value_type_name(value)
        if kind in _TYPES:
            return kind
        meta = self._metas[self._col] if 0 <= self._col < len(self._metas) else None
        declared = (meta.col_type if meta else "").upper()
        return "INTEGER" if "INT" in declared else "REAL" if "REAL" in declared else "TEXT"

    def _fill_hex_if_visible(self, *_args: object) -> None:
        value = self._current_value()
        if self.views.currentIndex() == _VIEW_HEX and isinstance(value, _BYTES):
            if not self.hex_edit.toPlainText():
                self.hex_edit.setPlainText(format_hex_dump(bytes(value)))

    def _fill_json_tree(self) -> None:
        if not self.tree_check.isChecked() or self.json_tree.topLevelItemCount():
            return
        try:
            root = json.loads(self.json_edit.toPlainText())
        except (ValueError, RecursionError):
            return
        budget = MAX_JSON_TREE_ITEMS
        # Breadth-first without recursion: nesting depth comes from the file.
        queue: list[tuple[Any, Any]] = [(self.json_tree.invisibleRootItem(), root)]
        while queue and budget > 0:
            parent, node = queue.pop(0)
            pairs = node.items() if isinstance(node, dict) else enumerate(node)
            for key, child in pairs:
                if budget <= 0:
                    break
                budget -= 1
                nested = isinstance(child, (dict, list))
                shown = f"{{{len(child)}}}" if isinstance(child, dict) else (
                    f"[{len(child)}]" if nested else json.dumps(child, ensure_ascii=False))
                item = QTreeWidgetItem(parent, [str(key), shown])
                if nested:
                    queue.append((item, child))
        if budget <= 0:
            QTreeWidgetItem(self.json_tree, ["…", "…"])
        self.json_tree.expandToDepth(0)

    def _on_tree_toggled(self, checked: bool) -> None:
        self.json_edit.setVisible(not checked)
        self.json_tree.setVisible(checked)
        self._fill_json_tree()

    def _on_wrap_toggled(self, checked: bool) -> None:
        modes = QPlainTextEdit.LineWrapMode
        for edit in (self.text_edit, self.json_edit):
            edit.setLineWrapMode(modes.WidgetWidth if checked else modes.NoWrap)

    def _on_text_changed(self) -> None:
        if not self._filling:
            self._validate_edit()

    def _edited_value(self) -> tuple[Any, str]:
        """(value, error) for the current text and type selector."""
        text = self.text_edit.toPlainText()
        kind = self.type_combo.currentText()
        if kind == "TEXT":
            return text.replace("\n", self._newline), ""
        number = parse_number(text)
        if number is None or (kind == "INTEGER" and not isinstance(number, int)):
            return None, safe_tr("Not a valid %s value", kind)
        return float(number) if kind == "REAL" else number, ""

    def _validate_edit(self, *_args: object) -> None:
        if self._filling:
            return
        _, error = self._edited_value()
        writable = not self.text_edit.isReadOnly()
        self.btn_apply.setEnabled(writable and not error)
        warning = ""
        if writable and not error and self.type_combo.currentText() == "TEXT":
            problem = json_error(self.text_edit.toPlainText())
            warning = f"JSON: {problem}" if problem else ""
        tokens = ThemeManager.instance().tokens()
        self.validation_label.setStyleSheet(
            f"color: {tokens.danger if error else tokens.warning}; font-size: {font_px('footnote')}px;")
        message = error if writable else ""
        self.validation_label.setText(message or warning)
        self.validation_label.setVisible(bool(message or warning))

    def apply_edit(self) -> None:
        """Request staging of the edited text with the selected type."""
        value, error = self._edited_value()
        if not error and not self.text_edit.isReadOnly():
            self._request_edit(self._col, value)

    def _replace_blob_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Replace BLOB…"), "", tr("All Files (*)"))
        if path:
            self.replace_blob_from(path)

    def replace_blob_from(self, path: str) -> bool:
        """Request the content of *path* as the new cell value."""
        try:
            size = os.path.getsize(path)
            if size > MAX_REPLACE_BLOB_BYTES:
                raise OSError(safe_tr("the file is larger than %s", format_size(MAX_REPLACE_BLOB_BYTES)))
            with open(path, "rb") as fh:
                data = fh.read(MAX_REPLACE_BLOB_BYTES + 1)
        except OSError as exc:
            self._show_problem(safe_tr("Could not read file:\n%s", exc))
            return False
        self._request_edit(self._col, data)
        return True

    def _show_problem(self, text: str) -> None:
        self.validation_label.setStyleSheet(f"color: {ThemeManager.instance().tokens().danger};")
        self.validation_label.setText(text)
        self.validation_label.show()

    def copy_value(self) -> None:
        view = self.views.currentWidget()
        if view is self.hex_edit:
            text = self.hex_edit.toPlainText()
        elif self.views.currentIndex() == _VIEW_JSON:
            text = self.json_edit.toPlainText()
        else:
            text = format_cell_value(self._current_value())
        QApplication.clipboard().setText(text)

    def _pop_out(self) -> None:
        self.pop_out_requested.emit(self._current_column(), self._current_value())

    def _save_blob_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save BLOB to File"), f"{self._current_column() or 'blob'}.bin", tr("All Files (*)"))
        if path:
            self.save_value_to(path)

    def save_value_to(self, path: str) -> bool:
        value = self._current_value()
        data = bytes(value) if isinstance(value, _BYTES) else str(value).encode("utf-8", "surrogatepass")
        try:
            with open(path, "wb") as fh:
                fh.write(data)
        except OSError as exc:
            _log.warning("Failed to save cell value to %s: %s", path, exc)
            self.edit_controls.show()
            self._show_problem(safe_tr("Export failed: %s", exc))
            return False
        return True

    # -- statistics ----------------------------------------------------

    def _fill_stats(self) -> None:
        column = self._current_column() if self._row >= 0 else ""
        if not column:
            self.invalidate_stats()
            return
        if column == self._stats_column:
            return
        job = self.stats_job_factory(column)
        if job is None:
            self.invalidate_stats()
            return
        self._stats_column = column
        self.stats_widget.start(job)

    # -- shared --------------------------------------------------------

    def cleanup(self) -> None:
        self.invalidate_stats()
        self.clear()

    def apply_theme(self, dark: bool) -> None:
        self._json_highlighter.set_theme(dark)
        self._validate_edit()
        self.stats_widget.update()

    def retranslate_ui(self) -> None:
        for index, title in enumerate((tr("Row Form"), tr("Cell"), tr("Column Stats"))):
            self.tabs.setTabText(index, title)
        for index, title in enumerate((tr("Text"), tr("JSON"), tr("Image"), tr("Hex"))):
            self.views.setTabText(index, title)
        self.row_form.setHorizontalHeaderLabels([tr("Name"), tr("Value"), ""])
        self.json_tree.setHeaderLabels([tr("Key"), tr("Value")])
        self.btn_form_null.setText(tr("Set NULL"))
        self.btn_set_null.setText(tr("Set NULL"))
        self.wrap_check.setText(tr("Word Wrap"))
        self.tree_check.setText(tr("Tree view"))
        self.btn_copy.setText(tr("Copy"))
        self.btn_pop_out.setText(tr("Pop Out…"))
        self.btn_save_blob.setText(tr("Save BLOB…"))
        self.type_label.setText(tr("Type"))
        self.btn_apply.setText(tr("Apply Edit"))
        self.btn_replace_blob.setText(tr("Replace BLOB…"))
        self.stats_widget.retranslate_ui()
        if self.isVisible():
            self._refresh_current_tab()
