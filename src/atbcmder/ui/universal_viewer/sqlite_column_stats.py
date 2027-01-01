"""Column statistics of the SQLite inspector: counts, numeric range, and most frequent values."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QFormLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space

from .sqlite_jobs import JobSlot, ReadOnlyJob
from .sqlite_model import format_cell_value
from .sqlite_query_builder import FilterCondition, FilterOp, build_where
from .sqlite_readonly import quote_sqlite_identifier

TOP_VALUES = 10


@dataclass(frozen=True)
class ColumnStats:
    column: str
    total: int
    non_null: int
    distinct: int
    numeric: int
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    average: Optional[float] = None
    sum: Optional[float] = None
    top: tuple[tuple[Any, int], ...] = ()

    @property
    def null_percent(self) -> float:
        return 100.0 * (self.total - self.non_null) / self.total if self.total else 0.0


class ColumnStatsRunnable(ReadOnlyJob):
    """Aggregates one column over the rows matched by the active filters."""

    def __init__(
        self,
        filepath: str,
        table: str,
        column: str,
        conditions: Sequence[FilterCondition] = (),
        raw_where: str = "",
        *,
        search_text: Optional[str] = None,
        search_columns: Sequence[str] = (),
    ) -> None:
        super().__init__(filepath)
        self._table = table
        self._column = column
        self._where_args = (tuple(conditions), raw_where, search_text, tuple(search_columns))

    def work(self, conn: sqlite3.Connection) -> None:
        conditions, raw_where, search_text, search_columns = self._where_args
        where, params = build_where(
            conditions, raw_where, search_text=search_text, search_columns=search_columns)
        col = quote_sqlite_identifier(self._column)
        source = f"FROM {quote_sqlite_identifier(self._table)}{where}"
        number = f"CASE WHEN typeof({col}) IN ('integer', 'real') THEN {col} END"
        # total() cannot overflow, unlike sum() over integers.
        row = conn.execute(
            f"SELECT count(*), count({col}), count(DISTINCT {col}), count({number}), "
            f"min({number}), max({number}), avg({number}), total({number}) {source}", params).fetchone()
        self.check_cancelled()
        top = conn.execute(
            f"SELECT {col}, count(*) AS n {source} GROUP BY 1 ORDER BY n DESC, 1 LIMIT {TOP_VALUES}",
            params).fetchall()
        self.publish(ColumnStats(
            self._column, *row[:7], sum=row[7] if row[3] else None,
            top=tuple((value, count) for value, count in top)))


class _FrequencyBar(QAbstractButton):
    """One clickable value with a bar proportional to its frequency."""

    def __init__(self, value: Any, count: int, fraction: float, parent: QWidget) -> None:
        super().__init__(parent)
        self._fraction = fraction
        self._count = f"{count:,}"
        text = " ".join(format_cell_value(value)[:200].split())
        self.setText(text)
        self.setAccessibleName(safe_tr("Filter by %s (%s rows)", text, self._count))
        self.setToolTip(tr("Show only rows with this value"))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(160, self.fontMetrics().height() + 2 * space("xs"))

    def paintEvent(self, _event: QPaintEvent) -> None:
        tokens = ThemeManager.instance().tokens()
        painter = QPainter(self)
        bar = QRect(0, 0, max(int(self.width() * self._fraction), 2), self.height())
        painter.fillRect(bar, QColor(tokens.size_bar_file))
        painter.fillRect(QRect(0, 0, 2, self.height()), QColor(tokens.accent))
        if self.hasFocus() or self.underMouse():
            painter.setPen(QColor(tokens.accent))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.setPen(QColor(tokens.text))
        inner = self.rect().adjusted(space("sm"), 0, -space("sm"), 0)
        metrics = painter.fontMetrics()
        count_width = metrics.horizontalAdvance(self._count)
        painter.drawText(inner, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._count)
        label = inner.adjusted(0, 0, -count_width - space("sm"), 0)
        painter.drawText(
            label, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight, max(label.width(), 0)))
        painter.end()


def _number(value: Optional[float]) -> str:
    if value is None:
        return "–"
    return f"{value:,}" if isinstance(value, int) else f"{value:,.6g}"


class ColumnStatsWidget(QWidget):
    """Shows :class:`ColumnStats`; clicking a frequent value asks for an equality filter."""

    filter_requested = Signal(object)  # FilterCondition

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._stats: Optional[ColumnStats] = None
        self._error = ""
        self._slot = JobSlot(self)
        self._slot.result.connect(self._on_stats)
        self._slot.failed.connect(self._on_failed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QWidget(scroll)
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(*insets("sm"))
        layout.setSpacing(space("sm"))
        self.status_label = QLabel(body)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self._form_host = QWidget(body)
        self._form = QFormLayout(self._form_host)
        self._form.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._form_host)
        self._rows = [(QLabel(self._form_host), QLabel(self._form_host)) for _ in range(8)]
        for name, value in self._rows:
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._form.addRow(name, value)
        self.top_label = QLabel(body)
        layout.addWidget(self.top_label)
        self._bars_host = QWidget(body)
        self._bars = QVBoxLayout(self._bars_host)
        self._bars.setContentsMargins(0, 0, 0, 0)
        self._bars.setSpacing(space("xxs"))
        layout.addWidget(self._bars_host)
        layout.addStretch(1)
        self.retranslate_ui()

    @property
    def stats(self) -> Optional[ColumnStats]:
        return self._stats

    @property
    def is_running(self) -> bool:
        return self._slot.is_running

    def bars(self) -> list[QAbstractButton]:
        items = (self._bars.itemAt(i).widget() for i in range(self._bars.count()))
        return [w for w in items if isinstance(w, QAbstractButton)]

    def start(self, job: ColumnStatsRunnable) -> None:
        self._stats = None
        self._error = ""
        self._slot.start(job)
        self._render()

    def clear(self) -> None:
        self._slot.cancel()
        self._stats = None
        self._error = ""
        self._render()

    def _on_stats(self, stats: object) -> None:
        if isinstance(stats, ColumnStats):
            self._stats = stats
            self._render()

    def _on_failed(self, message: str) -> None:
        self._error = message
        self._render()

    def _render(self) -> None:
        stats = self._stats
        while (item := self._bars.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        for widget in (self._form_host, self.top_label, self._bars_host):
            widget.setVisible(stats is not None)
        if stats is None:
            if self._error:
                text = safe_tr("Statistics failed: %s", self._error)
            elif self._slot.is_running:
                text = tr("Calculating…")
            else:
                text = tr("Select a cell to see statistics for its column.")
            self.status_label.setText(text)
            return
        self.status_label.setText(stats.column)
        values = (
            f"{stats.total:,}", f"{stats.non_null:,}", f"{stats.null_percent:.1f}%", f"{stats.distinct:,}",
            _number(stats.minimum), _number(stats.maximum), _number(stats.average), _number(stats.sum),
        )
        for (_, label), value in zip(self._rows, values, strict=True):
            label.setText(value)
        for i in range(4, 8):
            self._form.setRowVisible(i, stats.numeric > 0)
        largest = max((count for _, count in stats.top), default=1)
        for value, count in stats.top:
            bar = _FrequencyBar(value, count, count / largest, self._bars_host)
            condition = FilterCondition(stats.column, FilterOp.IS_NULL if value is None else FilterOp.EQ, value)
            bar.clicked.connect(lambda _checked=False, c=condition: self.filter_requested.emit(c))
            self._bars.addWidget(bar)

    def retranslate_ui(self) -> None:
        names = (
            tr("Rows"), tr("Non-NULL"), tr("NULL"), tr("Distinct"),
            tr("Minimum"), tr("Maximum"), tr("Average"), tr("Sum"),
        )
        for (label, _), name in zip(self._rows, names, strict=True):
            label.setText(name)
        self.top_label.setText(tr("Most frequent values"))
        self._render()
