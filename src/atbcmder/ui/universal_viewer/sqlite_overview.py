"""Database overview page of the SQLite viewer: metadata, largest tables, and integrity check."""
from __future__ import annotations

import sqlite3
from typing import Optional, Sequence

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space

from .email_helpers import format_size
from .sqlite_jobs import JobSlot, ReadOnlyJob
from .sqlite_readonly import DatabaseInfo

#: Bars shown in the ranking; the object tree lists everything.
MAX_RANKED = 100
_CARD_COLUMNS = 3


class IntegrityCheckRunnable(ReadOnlyJob):
    """Runs ``PRAGMA integrity_check``; publishes the list of problems (empty when sound)."""

    def work(self, conn: sqlite3.Connection) -> None:
        lines = [str(row[0]) for row in conn.execute("PRAGMA integrity_check")]
        self.publish([] if lines == ["ok"] else lines)


class _CountBar(QAbstractButton):
    """A table or view name with a bar proportional to its row count."""

    def __init__(self, name: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.name = name
        self.count = -1
        self.approximate = False
        self.fraction = 0.0
        self.setText(name)
        self.setToolTip(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def count_text(self) -> str:
        return f"{'~' if self.approximate else ''}{self.count:,}" if self.count >= 0 else "…"

    def set_count(self, count: int, largest: int, *, approximate: bool = False) -> None:
        self.count = count
        self.approximate = approximate
        self.fraction = count / largest if count > 0 and largest else 0.0
        self.setAccessibleName(f"{self.name} ({self.count_text()})" if count >= 0 else self.name)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(240, self.fontMetrics().height() + 2 * space("xs"))

    def paintEvent(self, _event: QPaintEvent) -> None:
        tokens = ThemeManager.instance().tokens()
        painter = QPainter(self)
        if self.fraction:
            painter.fillRect(
                QRect(0, 0, max(int(self.width() * self.fraction), 2), self.height()), QColor(tokens.size_bar_file))
        if self.hasFocus() or self.underMouse():
            painter.setPen(QColor(tokens.accent))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.setPen(QColor(tokens.text))
        inner = self.rect().adjusted(space("sm"), 0, -space("sm"), 0)
        metrics = painter.fontMetrics()
        count = self.count_text()
        painter.drawText(inner, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, count)
        width = max(inner.width() - metrics.horizontalAdvance(count) - space("sm"), 0)
        painter.drawText(
            inner, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(self.name, Qt.TextElideMode.ElideRight, width))
        painter.end()


class DatabaseOverviewWidget(QWidget):
    """What is in this file: facts about the database and its tables by row count."""

    table_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqliteDatabaseOverview")
        self._filepath = ""
        self._info: Optional[DatabaseInfo] = None
        self._counts: dict[str, int] = {}
        self._approximate: set[str] = set()
        self._bars: dict[str, _CountBar] = {}
        self._problems: Optional[list[str]] = None
        self._check_error = ""
        self._cancelled = False
        self._slot = JobSlot(self)
        self._slot.result.connect(self._on_checked)
        self._slot.failed.connect(self._on_check_failed)
        self._setup_ui()
        self.retranslate_ui()
        self.apply_theme()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget(scroll)
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("lg"))

        grid = QGridLayout()
        grid.setSpacing(space("lg"))
        layout.addLayout(grid)
        self._cards: list[tuple[QLabel, QLabel]] = []
        for i in range(9):
            card = QWidget(body)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(0, 0, 0, 0)
            card_layout.setSpacing(space("xxs"))
            title, value = QLabel(card), QLabel(card)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card_layout.addWidget(title)
            card_layout.addWidget(value)
            grid.addWidget(card, i // _CARD_COLUMNS, i % _CARD_COLUMNS)
            self._cards.append((title, value))

        check_row = QHBoxLayout()
        self.btn_check = QPushButton(body)
        self.btn_check.clicked.connect(self._toggle_check)
        self.check_label = QLabel(body)
        self.check_label.setWordWrap(True)
        self.check_label.setTextFormat(Qt.TextFormat.PlainText)
        self.check_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        check_row.addWidget(self.btn_check, 0, Qt.AlignmentFlag.AlignTop)
        check_row.addWidget(self.check_label, 1)
        layout.addLayout(check_row)

        self.ranking_label = QLabel(body)
        layout.addWidget(self.ranking_label)
        self._ranking = QVBoxLayout()
        self._ranking.setSpacing(space("xxs"))
        layout.addLayout(self._ranking)
        layout.addStretch(1)

    # -- content -------------------------------------------------------

    def set_database(self, filepath: str, info: DatabaseInfo, names: Sequence[str]) -> None:
        """Show *info* and one bar per table or view; counts arrive through :meth:`set_row_count`."""
        self.clear()
        self._filepath = filepath
        self._info = info
        self._counts = dict.fromkeys(names, -1)
        self.btn_check.setEnabled(True)
        self._render_cards()
        self._render_ranking()

    def clear(self) -> None:
        self._slot.cancel()
        self._filepath = ""
        self._info = None
        self._counts = {}
        self._approximate = set()
        self._problems = None
        self._check_error = ""
        self._cancelled = False
        self.btn_check.setEnabled(False)
        self._render_cards()
        self._render_ranking()
        self._render_check()

    def set_row_count(self, name: str, count: int, *, approximate: bool = False) -> None:
        if name in self._counts:
            self._counts[name] = count
            (self._approximate.add if approximate else self._approximate.discard)(name)
            self._render_ranking()

    def ranked_names(self) -> list[str]:
        """Names by row count, largest first; uncounted ones last."""
        return sorted(self._counts, key=lambda n: (-self._counts[n], n.casefold()))[:MAX_RANKED]

    def bar(self, name: str) -> Optional[QAbstractButton]:
        return self._bars.get(name)

    def _render_cards(self) -> None:
        info = self._info
        # PRAGMA names are identifiers that users look up as they are.
        titles = (
            tr("File size"), "SQLite", "page_count", "encoding", "journal_mode",
            "freelist_count", "user_version", "application_id", "page_size",
        )
        values = [""] * len(titles)
        if info is not None:
            def show(value: object) -> str:
                return "–" if value is None else f"{value:,}" if isinstance(value, int) else str(value)
            free = show(info.freelist_count)
            if info.freelist_bytes:
                free += f" ({format_size(info.freelist_bytes)})"
            values = [
                "–" if info.file_size is None else format_size(info.file_size),
                info.sqlite_version, show(info.page_count), show(info.encoding),
                (info.journal_mode or "–").upper(), free, show(info.user_version),
                "–" if info.application_id is None else f"{info.application_id} (0x{info.application_id & 0xFFFFFFFF:08X})",
                "–" if info.page_size is None else format_size(info.page_size),
            ]
        for (title, value), name, text in zip(self._cards, titles, values, strict=True):
            title.setText(name)
            value.setText(text)

    def _render_ranking(self) -> None:
        names = self.ranked_names()
        for name in [n for n in self._bars if n not in self._counts]:
            bar = self._bars.pop(name)
            self._ranking.removeWidget(bar)
            bar.hide()
            bar.deleteLater()
        largest = max(self._counts.values(), default=0)
        for position, name in enumerate(names):
            bar = self._bars.get(name)
            if bar is None:
                bar = _CountBar(name, self)
                bar.clicked.connect(lambda _checked=False, n=name: self.table_requested.emit(n))
                self._bars[name] = bar
            bar.set_count(self._counts[name], largest, approximate=name in self._approximate)
            if self._ranking.indexOf(bar) != position:
                self._ranking.removeWidget(bar)
                self._ranking.insertWidget(position, bar)
            bar.show()
        shown = set(names)
        for name, bar in self._bars.items():
            if name not in shown:
                bar.hide()

    # -- integrity check -----------------------------------------------

    @property
    def is_checking(self) -> bool:
        return self._slot.is_running

    @property
    def problems(self) -> Optional[list[str]]:
        """Problems from the last finished check, or ``None`` when none finished."""
        return self._problems

    def _toggle_check(self) -> None:
        if self._slot.is_running:
            self.cancel_check()
        else:
            self.run_integrity_check()

    def run_integrity_check(self) -> None:
        if not self._filepath:
            return
        self._problems = None
        self._check_error = ""
        self._cancelled = False
        self._slot.start(IntegrityCheckRunnable(self._filepath))
        self._render_check()

    def cancel_check(self) -> None:
        if self._slot.is_running:
            self._slot.cancel()
            self._cancelled = True
            self._render_check()

    def _on_checked(self, problems: object) -> None:
        self._slot.cancel()
        self._problems = list(problems) if isinstance(problems, list) else []
        self._render_check()

    def _on_check_failed(self, message: str) -> None:
        self._check_error = message
        self._render_check()

    def _render_check(self) -> None:
        tokens = ThemeManager.instance().tokens()
        color = tokens.secondary
        self.btn_check.setText(tr("Cancel") if self.is_checking else tr("Run Integrity Check"))
        if self.is_checking:
            text = tr("Loading…")
        elif self._check_error:
            text, color = self._check_error, tokens.danger
        elif self._cancelled:
            text = tr("Operation cancelled")
        elif self._problems is None:
            text = ""
        elif self._problems:
            text, color = "\n".join(self._problems), tokens.danger
        else:
            text, color = tr("No problems found"), tokens.success
        self.check_label.setText(text)
        self.check_label.setStyleSheet(f"color: {color};")

    # -- shared --------------------------------------------------------

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        for title, value in self._cards:
            title.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('footnote')}px;")
            value.setStyleSheet(f"font-size: {font_px('subhead')}px; font-weight: 600;")
        self.ranking_label.setStyleSheet(f"font-size: {font_px('callout')}px; font-weight: 600;")
        self._render_check()
        for bar in self._bars.values():
            bar.update()

    def retranslate_ui(self) -> None:
        self.ranking_label.setText(tr("Tables & Views"))
        self._render_cards()
        self._render_ranking()
        self._render_check()
