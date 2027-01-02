"""DocumentSearch — counted, highlighted find for QTextEdit-based viewer panels.

Rich-text panels (Markdown, Document, Presentation, Email, Notebook) used to
call ``QTextEdit.find`` once and report a fake ``1/1``.  This controller binds a
:class:`ViewerSearchBar` to a text widget: it collects every match (honouring
case / whole-word / regex), highlights them with extra selections, steps through
them with wrap-around, reports ``n/total`` and clears the highlights when the
search bar closes.
"""
from __future__ import annotations

import re
import weakref
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit

from .search_bar import ViewerSearchBar

TextWidget = QTextEdit | QPlainTextEdit

_ASTRAL_RE = re.compile("[\U00010000-\U0010ffff]")

_ALL_MATCHES = QColor(255, 214, 10, 90)
_CURRENT_MATCH = QColor(255, 159, 10, 200)


def compile_query(query: str, *, case_sensitive: bool, whole_word: bool,
                  is_regex: bool) -> re.Pattern[str]:
    """Compile a search-bar query; raises ``re.error`` for an invalid regex."""
    body = query if is_regex else re.escape(query)
    if whole_word:
        body = rf"\b(?:{body})\b"
    return re.compile(body, 0 if case_sensitive else re.IGNORECASE)


def _utf16_offsets(text: str) -> list[int]:
    """Map code-point index -> UTF-16 offset (QTextDocument positions are UTF-16)."""
    offsets = [0] * (len(text) + 1)
    pos = 0
    for i, ch in enumerate(text):
        offsets[i] = pos
        pos += 2 if ord(ch) > 0xFFFF else 1
    offsets[len(text)] = pos
    return offsets


class DocumentSearch(QObject):
    """Wires a ViewerSearchBar to a QTextEdit / QPlainTextEdit."""

    MAX_MATCHES = 10_000
    #: Delay before re-searching while the user types.
    DEBOUNCE_MS = 120

    def __init__(self, search_bar: ViewerSearchBar,
                 widget_provider: Callable[[], TextWidget]) -> None:
        super().__init__(search_bar)
        self._bar_ref: weakref.ReferenceType[ViewerSearchBar] = weakref.ref(search_bar)
        self._widget_provider: Optional[Callable[[], TextWidget]] = widget_provider
        self._matches: list[tuple[int, int]] = []
        self._index = -1
        self._highlighted: TextWidget | None = None

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self.refresh)

        search_bar.search_text_changed.connect(self._on_search_text_changed)
        search_bar.options_changed.connect(self._on_options_changed)
        search_bar.find_next_requested.connect(self.find_next)
        search_bar.find_prev_requested.connect(self.find_prev)
        search_bar.closed.connect(self.clear)

        self_ref = weakref.ref(self)
        search_bar.destroyed.connect(lambda *_: (ds := self_ref()) is not None and ds.cleanup())

    @property
    def _bar(self) -> Optional[ViewerSearchBar]:
        return self._bar_ref()

    def _on_search_text_changed(self, _text: str) -> None:
        self._debounce.start()

    def _on_options_changed(self, *_args: object) -> None:
        self.refresh()

    def cleanup(self) -> None:
        """Stop timers and drop widget provider references to break cycles on teardown."""
        self._debounce.stop()
        self._clear_highlights()
        self._matches = []
        self._index = -1
        self._widget_provider = None

    @property
    def match_count(self) -> int:
        return len(self._matches)

    @property
    def current_index(self) -> int:
        return self._index

    def refresh(self) -> None:
        """Recollect matches for the current query and jump to the first one."""
        self._debounce.stop()
        bar = self._bar
        provider = self._widget_provider
        if bar is None or provider is None:
            return
        widget = provider()
        self._clear_highlights()
        self._matches = []
        self._index = -1
        query = bar.search_text
        if not query:
            bar.set_match_info(0, 0)
            return
        try:
            pattern = compile_query(query, case_sensitive=bar.case_sensitive,
                                    whole_word=bar.whole_word, is_regex=bar.is_regex)
        except re.error as exc:
            bar.set_match_info(0, 0)
            bar.set_regex_error(str(exc))
            return

        text = widget.document().toPlainText()
        # Only characters beyond the BMP make the two kinds of positions differ.
        offsets = _utf16_offsets(text) if _ASTRAL_RE.search(text) else range(len(text) + 1)
        for match in pattern.finditer(text):
            if match.end() == match.start():
                continue  # Zero-width regex hits are not selectable.
            start = offsets[match.start()]
            self._matches.append((start, offsets[match.end()] - start))
            if len(self._matches) >= self.MAX_MATCHES:
                break

        if not self._matches:
            self._report()
            return
        cursor_pos = widget.textCursor().selectionStart()
        self._index = next((i for i, (s, _l) in enumerate(self._matches) if s >= cursor_pos), 0)
        self._show_current()

    def search(self, text: str, forward: bool = True) -> None:
        """Run *text* as the query immediately (programmatic entry point)."""
        bar = self._bar
        if bar is None:
            return
        if text != bar.search_text:
            bar.search_input.blockSignals(True)
            bar.search_input.setText(text)
            bar.search_input.blockSignals(False)
        self.refresh()
        if not forward and self._matches:
            self.find_prev()

    def _ensure_current(self) -> bool:
        bar = self._bar
        if bar is None:
            return False
        if self._debounce.isActive() or (not self._matches and bar.search_text):
            self.refresh()
            return False
        return bool(self._matches)

    def find_next(self) -> None:
        if not self._ensure_current():
            return
        self._index = (self._index + 1) % len(self._matches)
        self._show_current()

    def find_prev(self) -> None:
        if not self._ensure_current():
            return
        self._index = (self._index - 1) % len(self._matches)
        self._show_current()

    def clear(self) -> None:
        """Drop matches and highlights (search bar closed or content replaced)."""
        self._debounce.stop()
        self._clear_highlights()
        self._matches = []
        self._index = -1

    def _clear_highlights(self) -> None:
        if self._highlighted is not None:
            try:
                self._highlighted.setExtraSelections([])
            except RuntimeError:  # Widget already deleted.
                pass
            self._highlighted = None

    def _selection(self, doc: QTextDocument, start: int, length: int,
                   color: QColor) -> QTextEdit.ExtraSelection:
        sel = QTextEdit.ExtraSelection()
        cursor = QTextCursor(doc)
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setBackground(color)
        sel.cursor = cursor  # type: ignore[attr-defined]
        sel.format = fmt  # type: ignore[attr-defined]
        return sel

    def _show_current(self) -> None:
        bar = self._bar
        provider = self._widget_provider
        if bar is None or provider is None:
            return
        widget = provider()
        doc = widget.document()
        start, length = self._matches[self._index]
        selections = [
            self._selection(doc, s, n, _CURRENT_MATCH if i == self._index else _ALL_MATCHES)
            for i, (s, n) in enumerate(self._matches[:1000])
        ]
        if self._index >= 1000:
            selections.append(self._selection(doc, start, length, _CURRENT_MATCH))
        widget.setExtraSelections(selections)
        self._highlighted = widget

        cursor = QTextCursor(doc)
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        widget.setTextCursor(cursor)
        widget.ensureCursorVisible()
        self._report()

    def _report(self) -> None:
        """Show the number of the current match and how many there are."""
        bar = self._bar
        if bar is not None:
            bar.set_match_info(self._index + 1, len(self._matches))
