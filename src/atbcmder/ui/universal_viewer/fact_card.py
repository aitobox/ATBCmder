"""FactCard — a titled card of selectable label/value rows for file metadata."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space

from ..in_window_feedback import notify_in_window
from .viewer_palette import ViewerPalette, viewer_palette

#: Values longer than this are shortened on screen; copying always uses the full text.
MAX_VALUE_CHARS = 2000


@dataclass(frozen=True)
class Fact:
    """One row of a card. Rows without a value are left out."""

    label: str
    value: str
    mono: bool = False
    copyable: bool = False


@dataclass(frozen=True)
class Badge:
    """A short status next to the card title; *tone* is ``ok``, ``warn``, ``error`` or ``info``."""

    text: str
    tone: str = "info"


def badge_style(badge: Badge, pal: ViewerPalette) -> str:
    foreground, background, border = {
        "ok": (pal.success_fg, pal.canvas_bg, pal.success_fg),
        "warn": (pal.warn_fg, pal.warn_bg, pal.warn_border),
        "error": (pal.err_fg, pal.err_bg, pal.err_border),
    }.get(badge.tone, (pal.secondary_fg, pal.canvas_bg, pal.card_border))
    return (f"color: {foreground}; background: {background}; border: 1px solid {border}; border-radius: 4px; "
            f"padding: 1px 6px; font-size: {font_px('caption')}px; font-weight: 600;")


class FactCard(QFrame):
    """Shows a title, badges and facts; rebuild it with :meth:`set_facts`."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("FactCard")
        self.title = ""
        self.facts: list[Fact] = []
        self.badges: list[Badge] = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(*insets("lg"))
        self._grid.setHorizontalSpacing(space("lg"))
        self._grid.setVerticalSpacing(space("xs"))
        self._grid.setColumnStretch(1, 1)
        self.apply_theme()

    def set_facts(self, title: str, facts: Sequence[Fact], badges: Sequence[Badge] = ()) -> None:
        self.title = title
        self.facts = [fact for fact in facts if fact.value]
        self.badges = list(badges)
        self._rebuild()

    def as_text(self) -> str:
        """The card as plain text, one ``label: value`` per line."""
        lines = [self.title] if self.title else []
        lines += [badge.text for badge in self.badges]
        return "\n".join(lines + [f"{fact.label}: {fact.value}" for fact in self.facts])

    def _rebuild(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        pal = viewer_palette()
        row = 0
        if self.title or self.badges:
            self._grid.addWidget(self._title_row(pal), row, 0, 1, 3)
            row += 1
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        for fact in self.facts:
            label = QLabel(fact.label, self)
            label.setObjectName("FactLabel")
            self._grid.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            shown = fact.value if len(fact.value) <= MAX_VALUE_CHARS else fact.value[:MAX_VALUE_CHARS] + "…"
            value = QLabel(self)
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setText(shown)
            value.setWordWrap(True)
            value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            value.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
            value.setObjectName("FactValue")
            if fact.mono:
                value.setFont(mono)
            value.setAccessibleName(fact.label)
            value.setToolTip(shown if fact.mono else "")  # a long hash cannot wrap in a narrow pane
            self._grid.addWidget(value, row, 1)
            if fact.copyable:
                self._grid.addWidget(self._copy_button(fact), row, 2, Qt.AlignmentFlag.AlignTop)
            row += 1

    def _title_row(self, pal: ViewerPalette) -> QWidget:
        holder = QWidget(self)
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, space("xs"))
        layout.setSpacing(space("md"))
        title = QLabel(holder)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setText(self.title)
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        title.setStyleSheet(f"color: {pal.title_fg}; font-size: {font_px('subhead')}px; font-weight: 600;")
        layout.addWidget(title, 1)
        for badge in self.badges:
            label = QLabel(holder)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setText(badge.text)
            label.setStyleSheet(badge_style(badge, pal))
            layout.addWidget(label, 0, Qt.AlignmentFlag.AlignTop)
        return holder

    def _copy_button(self, fact: Fact) -> QToolButton:
        button = QToolButton(self)
        button.setText(tr("Copy"))
        button.setAutoRaise(True)
        button.setToolTip(tr("Copy to Clipboard"))
        button.setAccessibleName(f"{tr('Copy')} {fact.label}")
        button.clicked.connect(lambda: self._copy(fact))
        return button

    def _copy(self, fact: Fact) -> None:
        QApplication.clipboard().setText(fact.value)
        notify_in_window(self, safe_tr("Copied: %s", fact.label))

    def apply_theme(self) -> None:
        pal = viewer_palette()
        self.setStyleSheet(
            f"QFrame#FactCard {{ background: {pal.card_bg}; border: 1px solid {pal.card_border}; border-radius: 8px; }}"
            "QLabel { background: transparent; }"
            f"QLabel#FactLabel {{ color: {pal.secondary_fg}; font-size: {font_px('footnote')}px; }}"
            f"QLabel#FactValue {{ color: {pal.body_fg}; font-size: {font_px('footnote')}px; }}")
        if self.badges or self.title:
            self._rebuild()  # the title row carries its colours itself


class CardArea(QScrollArea):
    """Scrollable column of fact cards; cards without content are hidden."""

    def __init__(self, count: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget(self)
        self.column = QVBoxLayout(holder)
        self.column.setContentsMargins(*insets("lg"))
        self.column.setSpacing(space("lg"))
        self.cards = [FactCard(holder) for _ in range(count)]
        for card in self.cards:
            self.column.addWidget(card)
        self.column.addStretch(1)
        self.setWidget(holder)

    def set_card(self, number: int, title: str, facts: Sequence[Fact], badges: Sequence[Badge] = ()) -> None:
        card = self.cards[number]
        card.set_facts(title, facts, badges)
        card.setVisible(bool(card.facts or card.badges))

    def clear_cards(self) -> None:
        for number in range(len(self.cards)):
            self.set_card(number, "", [])
        self.verticalScrollBar().setValue(0)

    def as_text(self) -> str:
        return "\n\n".join(card.as_text() for card in self.cards if card.facts)

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.setStyleSheet(f"QScrollArea, QScrollArea > QWidget > QWidget {{ background: {pal.canvas_bg}; }}")
        for card in self.cards:
            card.apply_theme()
