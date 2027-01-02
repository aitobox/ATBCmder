"""ColumnFilterBar — conditions on single columns of a sheet."""
from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space

from .sheet_filters import ColumnFilter, FilterKind
from .sheet_model import column_letters

_MAX_CHIP_CHARS = 32
MAX_COLUMNS = 1000


def kind_label(kind: FilterKind) -> str:
    return {
        FilterKind.CONTAINS: tr("contains"),
        FilterKind.EQUALS: tr("equals"),
        FilterKind.EMPTY: tr("is empty"),
        FilterKind.NOT_EMPTY: tr("is not empty"),
    }[kind]


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _MAX_CHIP_CHARS else text[:_MAX_CHIP_CHARS - 1] + "…"


class ColumnFilterBar(QWidget):
    """Edits the column conditions of one sheet. All of them have to be met."""

    filters_changed = Signal()
    #: The button that removes every filter was pressed.
    clear_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._filters: list[ColumnFilter] = []
        self._names: list[str] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("sm", "xs"))
        layout.setSpacing(space("xs"))
        row = QHBoxLayout()
        row.setSpacing(space("xs"))
        layout.addLayout(row)
        self.column_combo = QComboBox(self)
        self.kind_combo = QComboBox(self)
        for combo, width in ((self.column_combo, 12), (self.kind_combo, 8)):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(width)
        for kind in FilterKind:
            self.kind_combo.addItem("", kind)
        self.value_edit = QLineEdit(self)
        self.value_edit.setMinimumWidth(80)
        self.btn_add = QPushButton(self)
        self.btn_clear = QPushButton(self)
        row.addWidget(self.column_combo, 1)
        row.addWidget(self.kind_combo)
        row.addWidget(self.value_edit, 2)
        row.addWidget(self.btn_add)
        row.addWidget(self.btn_clear)
        self._chips = QWidget(self)
        self._chip_row = QHBoxLayout(self._chips)
        self._chip_row.setContentsMargins(0, 0, 0, 0)
        self._chip_row.setSpacing(space("xs"))
        layout.addWidget(self._chips)
        self.kind_combo.currentIndexChanged.connect(self._sync_value_field)
        self.btn_add.clicked.connect(self.add_from_fields)
        self.value_edit.returnPressed.connect(self.add_from_fields)
        self.btn_clear.clicked.connect(self.clear_requested)
        self.retranslate_ui()

    @property
    def filters(self) -> tuple[ColumnFilter, ...]:
        return tuple(self._filters)

    def set_columns(self, names: Sequence[str], count: int) -> None:
        """Offer *count* columns, named after the cells of the first row."""
        labels = []
        for column in range(min(count, MAX_COLUMNS)):
            name = _short(names[column]) if column < len(names) else ""
            labels.append(f"{column_letters(column)} – {name}" if name else column_letters(column))
        if labels == self._names:
            return
        self._names = labels
        current = max(0, self.column_combo.currentIndex())
        self.column_combo.clear()
        self.column_combo.addItems(labels)
        self.column_combo.setCurrentIndex(min(current, len(labels) - 1))
        self._rebuild_chips()

    def start_filter(self, column: int) -> None:
        """Let the user type a condition for *column*."""
        self.column_combo.setCurrentIndex(column)
        self.value_edit.setFocus()

    def reset(self) -> None:
        """Forget the conditions without a signal."""
        self._filters = []
        self.value_edit.clear()
        self._rebuild_chips()

    def add_from_fields(self) -> bool:
        column, kind, value = self.column_combo.currentIndex(), self.kind_combo.currentData(), self.value_edit.text()
        if column < 0 or (kind.needs_value and not value.strip()):
            return False
        condition = ColumnFilter(column, kind, value.strip() if kind.needs_value else "")
        self.value_edit.clear()
        if condition not in self._filters:
            self._filters.append(condition)
            self._rebuild_chips()
            self.filters_changed.emit()
        return True

    def remove(self, condition: ColumnFilter) -> None:
        if condition in self._filters:
            self._filters.remove(condition)
            self._rebuild_chips()
            self.filters_changed.emit()

    def chip_texts(self) -> list[str]:
        texts = []
        for condition in self._filters:
            name = (self._names[condition.column] if condition.column < len(self._names)
                    else column_letters(condition.column))
            texts.append(f"{name} {kind_label(condition.kind)} {_short(condition.value)}".rstrip())
        return texts

    def _rebuild_chips(self) -> None:
        while (item := self._chip_row.takeAt(0)) is not None:
            if widget := item.widget():
                widget.hide()
                widget.deleteLater()
        self._chips.setVisible(bool(self._filters))
        tokens = ThemeManager.instance().tokens()
        for condition, text in zip(self._filters, self.chip_texts(), strict=True):
            chip = QPushButton(f"{text}  ✕".replace("&", "&&"), self._chips)
            chip.setToolTip(tr("Remove"))
            chip.setAccessibleName(f"{tr('Remove')}: {text}")
            chip.setStyleSheet(
                f"QPushButton {{ background: {tokens.pill_bg}; color: {tokens.pill_fg};"
                f" border: 1px solid {tokens.hairline}; border-radius: {space('sm')}px;"
                f" padding: {space('xxs')}px {space('md')}px; }}"
                f"QPushButton:focus {{ border-color: {tokens.focus}; }}")
            chip.clicked.connect(lambda _checked=False, which=condition: self.remove(which))
            self._chip_row.addWidget(chip)
        self._chip_row.addStretch(1)

    def _sync_value_field(self) -> None:
        kind = self.kind_combo.currentData()
        self.value_edit.setEnabled(kind is None or kind.needs_value)

    def apply_theme(self) -> None:
        self._rebuild_chips()

    def retranslate_ui(self) -> None:
        for index in range(self.kind_combo.count()):
            self.kind_combo.setItemText(index, kind_label(self.kind_combo.itemData(index)))
        self.column_combo.setAccessibleName(tr("Columns"))
        self.kind_combo.setAccessibleName(tr("Filter"))
        self.value_edit.setPlaceholderText(tr("Value"))
        self.value_edit.setAccessibleName(tr("Value"))
        self.btn_add.setText(tr("Add"))
        self.btn_clear.setText(tr("Reset All"))
        self._rebuild_chips()
