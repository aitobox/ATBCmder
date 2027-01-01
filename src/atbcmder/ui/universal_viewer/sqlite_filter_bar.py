"""Filter bar of the SQLite data grid: visual conditions or a raw WHERE expression."""
from __future__ import annotations

from typing import Callable, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, space

from .sqlite_model import format_cell_value
from .sqlite_query_builder import (
    FilterCondition,
    FilterOp,
    coerce_filter_value,
    conditions_to_where_sql,
)
from .sqlite_readonly import ColumnMeta

MODE_VISUAL = "visual"
MODE_WHERE = "where"

_CHIP_VALUE_CHARS = 32


def operator_label(op: FilterOp) -> str:
    """Translated operator name; the comparison operators are shown as symbols."""
    symbols = {
        FilterOp.EQ: "=", FilterOp.NE: "≠", FilterOp.GT: ">", FilterOp.GE: "≥",
        FilterOp.LT: "<", FilterOp.LE: "≤",
    }
    if op in symbols:
        return symbols[op]
    return {
        FilterOp.CONTAINS: tr("contains"),
        FilterOp.NOT_CONTAINS: tr("does not contain"),
        FilterOp.STARTS_WITH: tr("starts with"),
        FilterOp.ENDS_WITH: tr("ends with"),
        FilterOp.IS_NULL: tr("is NULL"),
        FilterOp.IS_NOT_NULL: tr("is not NULL"),
    }[op]


class SqliteFilterBar(QWidget):
    """Edits the active filter of one table.

    The host supplies ``validator`` (returns an error for a bad WHERE expression) and
    ``change_guard`` (returns False to keep the current filter, e.g. when the user wants to
    keep unsaved edits).  ``filters_changed`` fires only when the effective filter changed.
    """

    filters_changed = Signal()
    open_in_sql_requested = Signal()
    #: Set of hidden column names.
    hidden_columns_changed = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqliteFilterBar")
        self.validator: Callable[[str], Optional[str]] = lambda _expression: None
        self.change_guard: Callable[[], bool] = lambda: True
        self._columns: list[ColumnMeta] = []
        self._conditions: list[FilterCondition] = []
        self._raw_where = ""
        self._mode = MODE_VISUAL
        self._hidden: set[str] = set()
        self._setup_ui()
        self.retranslate_ui()
        self.apply_theme()

    # -- construction --------------------------------------------------

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xs"))
        row = QHBoxLayout()
        row.setSpacing(space("xs"))
        layout.addLayout(row)

        self.btn_visual = QPushButton(self)
        self.btn_where = QPushButton(self)
        self._mode_group = QButtonGroup(self)
        for button in (self.btn_visual, self.btn_where):
            button.setCheckable(True)
            self._mode_group.addButton(button)
            row.addWidget(button)
        self.btn_visual.setChecked(True)

        self._stack = QStackedWidget(self)
        row.addWidget(self._stack, 1)

        visual = QWidget(self._stack)
        visual_row = QHBoxLayout(visual)
        visual_row.setContentsMargins(0, 0, 0, 0)
        visual_row.setSpacing(space("xs"))
        self.column_combo = QComboBox(visual)
        self.column_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.column_combo.setMinimumContentsLength(10)
        self.op_combo = QComboBox(visual)
        for op in FilterOp:
            self.op_combo.addItem("", op)
        self.value_edit = QLineEdit(visual)
        self.btn_add = QPushButton(visual)
        visual_row.addWidget(self.column_combo, 1)
        visual_row.addWidget(self.op_combo)
        visual_row.addWidget(self.value_edit, 2)
        visual_row.addWidget(self.btn_add)
        self._stack.addWidget(visual)

        raw = QWidget(self._stack)
        raw_row = QHBoxLayout(raw)
        raw_row.setContentsMargins(0, 0, 0, 0)
        raw_row.setSpacing(space("xs"))
        self.where_edit = QLineEdit(raw)
        self.btn_apply = QPushButton(raw)
        raw_row.addWidget(self.where_edit, 1)
        raw_row.addWidget(self.btn_apply)
        self._stack.addWidget(raw)

        self.btn_clear = QPushButton(self)
        self.btn_columns = QToolButton(self)
        self.btn_columns.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.columns_menu = QMenu(self.btn_columns)
        self.btn_columns.setMenu(self.columns_menu)
        self.btn_open_sql = QPushButton(self)
        for widget in (self.btn_clear, self.btn_columns, self.btn_open_sql):
            row.addWidget(widget)

        self._chips = QWidget(self)
        self._chip_row = QHBoxLayout(self._chips)
        self._chip_row.setContentsMargins(0, 0, 0, 0)
        self._chip_row.setSpacing(space("xs"))
        self._chips.hide()
        layout.addWidget(self._chips)

        self.message_label = QLabel(self)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.hide()
        layout.addWidget(self.message_label)

        self.btn_visual.clicked.connect(lambda: self.set_mode(MODE_VISUAL))
        self.btn_where.clicked.connect(lambda: self.set_mode(MODE_WHERE))
        self.op_combo.currentIndexChanged.connect(self._sync_value_field)
        self.btn_add.clicked.connect(self.add_from_fields)
        self.value_edit.returnPressed.connect(self.add_from_fields)
        self.btn_apply.clicked.connect(self.apply_where_text)
        self.where_edit.returnPressed.connect(self.apply_where_text)
        self.btn_clear.clicked.connect(self.clear_filters)
        self.btn_open_sql.clicked.connect(self.open_in_sql_requested)

    # -- state ---------------------------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def conditions(self) -> list[FilterCondition]:
        """Conditions in effect; empty while a raw WHERE expression is used instead."""
        return list(self._conditions) if self._mode == MODE_VISUAL else []

    @property
    def raw_where(self) -> str:
        return self._raw_where if self._mode == MODE_WHERE else ""

    @property
    def is_active(self) -> bool:
        return bool(self.conditions or self.raw_where)

    @property
    def hidden_columns(self) -> set[str]:
        return set(self._hidden)

    def set_table(self, columns: Sequence[ColumnMeta]) -> None:
        """Start afresh for another table, without emitting ``filters_changed``."""
        self._columns = [c for c in columns if c.hidden != 1]
        self._conditions = []
        self._raw_where = ""
        self._hidden = set()
        self._show_mode(MODE_VISUAL)
        self.column_combo.clear()
        for column in self._columns:
            self.column_combo.addItem(column.name, column.name)
        self.value_edit.clear()
        self.where_edit.clear()
        self._show_message("")
        self._rebuild_chips()
        self._rebuild_columns_menu()
        self.setEnabled(bool(self._columns))

    def restore(self, conditions: Sequence[FilterCondition], raw_where: str = "") -> None:
        """Adopt a known filter without asking the guard or emitting ``filters_changed``."""
        self._conditions = list(conditions)
        self._raw_where = raw_where
        self.where_edit.setText(raw_where)
        self._show_mode(MODE_WHERE if raw_where else MODE_VISUAL)

    def _show_mode(self, mode: str) -> None:
        self._mode = mode
        (self.btn_visual if mode == MODE_VISUAL else self.btn_where).setChecked(True)
        self._stack.setCurrentIndex(0 if mode == MODE_VISUAL else 1)
        self._rebuild_chips()

    def set_mode(self, mode: str) -> None:
        """Switch modes, carrying chips over as SQL or restoring the chips held before."""
        if mode == self._mode:
            return
        chips_sql = conditions_to_where_sql(self._conditions)
        if mode == MODE_WHERE:
            self._raw_where = chips_sql  # same rows, so nothing to reload
            self.where_edit.setText(chips_sql)
            self._show_message("")
            self._show_mode(MODE_WHERE)
            return
        paused = self._raw_where
        changed = paused != chips_sql
        if changed and not self.change_guard():
            self._show_mode(MODE_WHERE)
            return
        self._show_mode(MODE_VISUAL)
        self._raw_where = ""
        self._show_message(safe_tr("WHERE clause replaced by the visual filter: %s", paused) if changed and paused else "")
        if changed:
            self.filters_changed.emit()

    def set_conditions(self, conditions: Sequence[FilterCondition]) -> bool:
        """Replace the filter with visual *conditions*; False when the guard refused."""
        conditions = list(conditions)
        if self._mode == MODE_VISUAL and conditions == self._conditions:
            return True
        if not self.change_guard():
            return False
        self._conditions = conditions
        self._raw_where = ""
        self._show_message("")
        self._show_mode(MODE_VISUAL)
        self.filters_changed.emit()
        return True

    def add_condition(self, condition: FilterCondition) -> bool:
        base = self._conditions if self._mode == MODE_VISUAL else []
        return condition in base or self.set_conditions([*base, condition])

    def remove_condition(self, index: int) -> bool:
        if not 0 <= index < len(self._conditions):
            return False
        return self.set_conditions(self._conditions[:index] + self._conditions[index + 1:])

    def add_from_fields(self) -> bool:
        """Add the condition described by the column, operator and value fields."""
        name = self.column_combo.currentData()
        op = self.op_combo.currentData()
        meta = next((c for c in self._columns if c.name == name), None)
        if meta is None or not isinstance(op, FilterOp):
            return False
        value = None
        if op.needs_value:
            text = self.value_edit.text()
            pattern = op in (
                FilterOp.CONTAINS, FilterOp.NOT_CONTAINS, FilterOp.STARTS_WITH, FilterOp.ENDS_WITH)
            if pattern and not text:
                return False
            value = text if pattern else coerce_filter_value(text, meta.col_type)
        if not self.add_condition(FilterCondition(meta.name, op, value)):
            return False
        self.value_edit.clear()
        return True

    def apply_where_text(self) -> bool:
        """Validate and apply the WHERE field; an invalid expression keeps the current filter."""
        text = self.where_edit.text().strip()
        if text:
            error = self.validator(text)
            if error:
                self._show_message(safe_tr("Invalid WHERE expression: %s", error), error=True)
                return False
        self._show_message("")
        if text == self._raw_where:
            return True
        if not self.change_guard():
            return False
        self._raw_where = text
        self.filters_changed.emit()
        return True

    def clear_filters(self) -> bool:
        """Remove the active filter and the chips held in reserve."""
        if self.is_active and not self.change_guard():
            return False
        changed = self.is_active
        self._conditions = []
        self._raw_where = ""
        self.value_edit.clear()
        self.where_edit.clear()
        self._show_message("")
        self._rebuild_chips()
        if changed:
            self.filters_changed.emit()
        return True

    # -- widgets -------------------------------------------------------

    def _show_message(self, text: str, *, error: bool = False) -> None:
        tokens = ThemeManager.instance().tokens()
        self.message_label.setText(text)
        self.message_label.setProperty("error", error)
        self.message_label.setStyleSheet(
            f"color: {tokens.danger if error else tokens.secondary}; font-size: {font_px('footnote')}px;")
        self.message_label.setVisible(bool(text))

    def _sync_value_field(self) -> None:
        op = self.op_combo.currentData()
        self.value_edit.setEnabled(isinstance(op, FilterOp) and op.needs_value)

    def chip_texts(self) -> list[str]:
        texts = []
        for cond in self._conditions:
            text = f"{cond.column} {operator_label(cond.op)}"
            if cond.op.needs_value:
                value = format_cell_value(cond.value)
                if len(value) > _CHIP_VALUE_CHARS:
                    value = value[:_CHIP_VALUE_CHARS - 1] + "…"
                text += f" {value}"
            texts.append(text)
        return texts

    def _rebuild_chips(self) -> None:
        while (item := self._chip_row.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        visible = self._mode == MODE_VISUAL and bool(self._conditions)
        self._chips.setVisible(visible)
        if not visible:
            return
        tokens = ThemeManager.instance().tokens()
        for i, text in enumerate(self.chip_texts()):
            if i:
                self._chip_row.addWidget(QLabel("AND", self._chips))
            chip = QPushButton(f"{text}  ✕".replace("&", "&&"), self._chips)
            chip.setToolTip(tr("Remove this condition"))
            chip.setAccessibleName(safe_tr("Remove condition %s", text))
            chip.setStyleSheet(
                f"QPushButton {{ background: {tokens.pill_bg}; color: {tokens.pill_fg};"
                f" border: 1px solid {tokens.hairline}; border-radius: {space('sm')}px;"
                f" padding: {space('xxs')}px {space('md')}px; }}"
                f"QPushButton:focus {{ border-color: {tokens.focus}; }}")
            chip.clicked.connect(lambda _checked=False, index=i: self.remove_condition(index))
            self._chip_row.addWidget(chip)
        self._chip_row.addStretch(1)

    def _rebuild_columns_menu(self) -> None:
        self.columns_menu.clear()
        reset = self.columns_menu.addAction(tr("Reset All"))
        reset.triggered.connect(self.reset_columns)
        self.columns_menu.addSeparator()
        for column in self._columns:
            action = QAction(column.name.replace("&", "&&"), self.columns_menu)
            action.setCheckable(True)
            action.setChecked(column.name not in self._hidden)
            action.toggled.connect(
                lambda shown, name=column.name: self.set_column_visible(name, shown))
            self.columns_menu.addAction(action)

    def set_column_visible(self, name: str, visible: bool) -> None:
        """Show or hide one column; the last visible column always stays."""
        hidden = self._hidden - {name} if visible else self._hidden | {name}
        if hidden == self._hidden:
            return
        if len(hidden) < len({c.name for c in self._columns}):
            self._hidden = hidden
            self.hidden_columns_changed.emit(set(hidden))
        self._sync_column_checks()

    def reset_columns(self) -> None:
        if self._hidden:
            self._hidden = set()
            self.hidden_columns_changed.emit(set())
        self._sync_column_checks()

    def _sync_column_checks(self) -> None:
        for action, column in zip(self.columns_menu.actions()[2:], self._columns, strict=True):
            action.blockSignals(True)
            action.setChecked(column.name not in self._hidden)
            action.blockSignals(False)

    def apply_theme(self) -> None:
        self._show_message(self.message_label.text(), error=bool(self.message_label.property("error")))
        self._rebuild_chips()

    def retranslate_ui(self) -> None:
        self.btn_visual.setText(tr("Visual"))
        self.btn_visual.setToolTip(tr("Build a filter from conditions"))
        self.btn_where.setText("WHERE")
        self.btn_where.setToolTip(tr("Type a SQL WHERE expression"))
        for i in range(self.op_combo.count()):
            self.op_combo.setItemText(i, operator_label(self.op_combo.itemData(i)))
        self.column_combo.setAccessibleName(tr("Filter column"))
        self.op_combo.setAccessibleName(tr("Filter operator"))
        self.value_edit.setPlaceholderText(tr("Value"))
        self.btn_add.setText(tr("Add Condition"))
        self.where_edit.setPlaceholderText(tr("Expression, for example: id > 100 AND name LIKE 'A%'"))
        self.btn_apply.setText(tr("Apply"))
        self.btn_clear.setText(tr("Clear"))
        self.btn_columns.setText(tr("Columns"))
        self.btn_open_sql.setText(tr("Open in SQL"))
        self.btn_open_sql.setToolTip(tr("Open the current filter and sort order in the SQL Console"))
        self._sync_value_field()
        self._rebuild_chips()
        self._rebuild_columns_menu()
