"""Adds rendered HTML to a text browser a slice at a time.

``QTextDocument.setHtml`` holds the GIL, and its cost grows faster than its input:
seconds for 1 MB.  :class:`HtmlFiller` shows the first slice at once and adds the
others a few milliseconds per event-loop turn, so the window stays responsive.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional, Sequence

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QTextBlock, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QTextBrowser

from .html_slices import CONTINUED
from .panel_job import note_model_call

#: GUI-thread time spent on slices per event-loop turn.
SLICE_BUDGET_S = 0.006

#: The tags a fragment opens before its first text.
_OPENING_RE = re.compile(r"(?:\s*<(?!/)[^>]+>(?:\s*</a>)?)+")
_TAG_NAME_RE = re.compile(r"<([a-zA-Z][a-zA-Z0-9]*)")
_VARIABLE_ATTR_RE = re.compile(r"""\s(?:id|name|href|title)="[^"]*\"""")
_NO_CLOSING_TAG = frozenset({"br", "hr", "img", "col", "wbr", "input", "a"})

Wrap = Callable[[str], str]


def unwrapped(html: str) -> str:
    """The :data:`Wrap` that changes nothing."""
    return html


class HtmlFiller(QObject):
    """Fills one browser or document; *wrap* turns a body fragment into a page with its style sheet."""

    def __init__(self, browser: QTextBrowser | QTextDocument) -> None:
        super().__init__(browser)
        self._browser = browser
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._step)
        self._slices: list[str] = []
        self._next = 0
        self._more_to_come = False
        self._on_slice: Optional[Callable[[int], None]] = None
        self._wrap: Wrap = unwrapped
        self._on_done: Optional[Callable[[], None]] = None
        self._block_formats: dict[str, QTextBlockFormat] = {}

    @property
    def is_running(self) -> bool:
        return self._on_done is not None

    @property
    def placed(self) -> int:
        """How many slices are in the document."""
        return self._next

    def _document(self) -> QTextDocument:
        return self._browser if isinstance(self._browser, QTextDocument) else self._browser.document()

    def cancel(self) -> None:
        self._timer.stop()
        self._slices = []
        self._next = 0
        self._more_to_come = False
        self._on_done = self._on_slice = None
        self._wrap = unwrapped

    def fill_slices(
        self, slices: Sequence[str], wrap: Wrap, on_done: Callable[[], None], *,
        more_to_come: bool = False, on_slice: Optional[Callable[[int], None]] = None,
    ) -> None:
        """Replace the browser's content; *on_done* runs once all of it is in place.

        With *more_to_come*, :meth:`append` adds slices until :meth:`finish` is called.
        *on_slice* gets the number of slices in place, once for each turn of the event loop.
        """
        self.cancel()
        self._wrap = wrap
        self._block_formats = {}
        self._browser.setHtml(wrap(slices[0] if slices else ""))
        if len(slices) < 2 and not more_to_come:
            on_done()
            return
        self._slices = list(slices)
        self._more_to_come = more_to_come
        self._on_done, self._on_slice = on_done, on_slice
        self._next = 1
        self._timer.start(0)

    def append(self, slices: Sequence[str]) -> None:
        """Add slices to a document that was started with *more_to_come*."""
        if self._more_to_come:
            self._slices.extend(slices)
            self._timer.start(0)

    def complete_now(self) -> None:
        """Place all slices at hand without returning to the event loop."""
        while self.is_running and (self._next < len(self._slices) or not self._more_to_come):
            self._step()

    def finish(self) -> None:
        """No slices will follow; the document is done once those at hand are in place."""
        if self._more_to_come:
            self._more_to_come = False
            self._timer.start(0)

    def insert(self, cursor: QTextCursor, html: str) -> None:
        """Insert the fragment *html* into the empty block at *cursor*."""
        first_block = cursor.block().blockNumber()
        cursor.insertHtml(self._wrap(html))
        # Inserting a fragment drops the block format (margins, heading level) of its first block.
        opening = _OPENING_RE.match(html)
        if opening is not None:
            block = self._document().findBlockByNumber(first_block)
            QTextCursor(block).setBlockFormat(self._block_format(opening.group(0)))

    def _step(self) -> None:
        on_done = self._on_done
        if on_done is None:
            return
        deadline = time.perf_counter() + SLICE_BUDGET_S
        while self._next < len(self._slices):
            note_model_call()
            cursor = QTextCursor(self._document())
            cursor.movePosition(QTextCursor.MoveOperation.End)
            markup = self._slices[self._next]
            if markup.startswith(CONTINUED):
                self._insert_continued(cursor, markup)
            else:
                cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
                self.insert(cursor, markup)
            self._next += 1
            note_model_call()
            if time.perf_counter() >= deadline:
                break
        if self._on_slice is not None:
            self._on_slice(self._next)
            if self._on_done is not on_done:
                return  # something else is being shown now
        if self._next < len(self._slices):
            self._timer.start(0)
            return
        if self._more_to_come:
            return
        self.cancel()
        on_done()

    def _insert_continued(self, cursor: QTextCursor, markup: str) -> None:
        """Go on with the element that the text so far ends in, without a visible seam."""
        name = _TAG_NAME_RE.search(markup, len(CONTINUED))
        kind = name[1].lower() if name is not None else ""
        before = cursor.block()
        number = before.blockNumber()
        if kind in ("ul", "ol"):
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            cursor.insertHtml(self._wrap(markup))
            # Qt leaves the new block empty and starts the list in the next one.
            joint = QTextCursor(self._document().findBlockByNumber(number))
            joint.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            joint.deleteChar()
            first = self._document().findBlockByNumber(number + 1)
            _set_margins(joint.block(), bottom=first.blockFormat().bottomMargin())
        elif kind == "table":
            cursor.insertHtml(self._wrap(markup))
            # The empty block that Qt keeps after a table separates the two parts.
            thin = QTextBlockFormat()
            thin.setLineHeight(1, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
            QTextCursor(self._document().findBlockByNumber(number)).setBlockFormat(thin)
            upper = QTextCursor(self._document().findBlockByNumber(number - 1)).currentTable()
            lower = QTextCursor(self._document().findBlockByNumber(number + 1)).currentTable()
            if upper is not None and lower is not None:
                layout = upper.format()
                layout.setBottomMargin(0)
                upper.setFormat(layout)
                layout = lower.format()
                layout.setTopMargin(0)
                lower.setFormat(layout)
        else:
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            self.insert(cursor, markup.removeprefix(CONTINUED))
            first = self._document().findBlockByNumber(number + 1)
            if kind == "pre":
                _set_margins(self._document().findBlockByNumber(number), bottom=0)
                _set_margins(first, top=0, bottom=0)
            elif kind == "p":
                _set_margins(self._document().findBlockByNumber(number), bottom=0)

    def _block_format(self, opening: str) -> QTextBlockFormat:
        """The format of a block that starts with the tags *opening*."""
        opening = _VARIABLE_ATTR_RE.sub("", opening)
        cached = self._block_formats.get(opening)
        if cached is None:
            names = [n.lower() for n in _TAG_NAME_RE.findall(opening)]
            closing = "".join(f"</{name}>" for name in reversed(names) if name not in _NO_CLOSING_TAG)
            sample = QTextDocument()
            sample.setDefaultFont(self._document().defaultFont())
            # A leading paragraph keeps the sample from getting the first-in-document margin.
            sample.setHtml(self._wrap(f"<p>x</p>{opening}x{closing}<p>x</p>"))
            cached = sample.begin().next().blockFormat()
            self._block_formats[opening] = cached
        return cached


def _set_margins(block: QTextBlock, **margins: float) -> None:
    layout = block.blockFormat()
    if "top" in margins:
        layout.setTopMargin(margins["top"])
    if "bottom" in margins:
        layout.setBottomMargin(margins["bottom"])
    QTextCursor(block).setBlockFormat(layout)
