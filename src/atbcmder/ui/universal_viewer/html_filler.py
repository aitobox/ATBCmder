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
from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QTextBrowser

#: GUI-thread time spent on slices per event-loop turn.
SLICE_BUDGET_S = 0.006

#: The tags a fragment opens before its first text.
_OPENING_RE = re.compile(r"(?:\s*<(?!/)[^>]+>(?:\s*</a>)?)+")
_TAG_NAME_RE = re.compile(r"<([a-zA-Z][a-zA-Z0-9]*)")
_VARIABLE_ATTR_RE = re.compile(r"""\s(?:id|name|href|title)="[^"]*\"""")
_NO_CLOSING_TAG = frozenset({"br", "hr", "img", "col", "wbr", "input", "a"})

Wrap = Callable[[str], str]


class HtmlFiller(QObject):
    """Fills one browser; *wrap* turns a body fragment into a document with its style sheet."""

    def __init__(self, browser: QTextBrowser) -> None:
        super().__init__(browser)
        self._browser = browser
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._step)
        self._slices: Sequence[str] = ()
        self._next = 0
        self._wrap: Wrap = lambda html: html
        self._on_done: Optional[Callable[[], None]] = None
        self._block_formats: dict[str, QTextBlockFormat] = {}

    @property
    def is_running(self) -> bool:
        return self._on_done is not None

    def cancel(self) -> None:
        self._timer.stop()
        self._slices = ()
        self._next = 0
        self._on_done = None

    def fill_slices(self, slices: Sequence[str], wrap: Wrap, on_done: Callable[[], None]) -> None:
        """Replace the browser's content; *on_done* runs once all of it is in place."""
        self.cancel()
        self._wrap = wrap
        self._block_formats = {}
        self._browser.setHtml(wrap(slices[0] if slices else ""))
        if len(slices) < 2:
            on_done()
            return
        self._slices = slices
        self._on_done = on_done
        self._next = 1
        self._timer.start(0)

    def insert(self, cursor: QTextCursor, html: str) -> None:
        """Insert the fragment *html* into the empty block at *cursor*."""
        first_block = cursor.block().blockNumber()
        cursor.insertHtml(self._wrap(html))
        # Inserting a fragment drops the block format (margins, heading level) of its first block.
        opening = _OPENING_RE.match(html)
        if opening is not None:
            block = self._browser.document().findBlockByNumber(first_block)
            QTextCursor(block).setBlockFormat(self._block_format(opening.group(0)))

    def _step(self) -> None:
        on_done = self._on_done
        if on_done is None:
            return
        deadline = time.perf_counter() + SLICE_BUDGET_S
        while self._next < len(self._slices):
            cursor = QTextCursor(self._browser.document())
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            self.insert(cursor, self._slices[self._next])
            self._next += 1
            if time.perf_counter() >= deadline:
                break
        if self._next < len(self._slices):
            self._timer.start(0)
            return
        self.cancel()
        on_done()

    def _block_format(self, opening: str) -> QTextBlockFormat:
        """The format of a block that starts with the tags *opening*."""
        opening = _VARIABLE_ATTR_RE.sub("", opening)
        cached = self._block_formats.get(opening)
        if cached is None:
            names = [n.lower() for n in _TAG_NAME_RE.findall(opening)]
            closing = "".join(f"</{name}>" for name in reversed(names) if name not in _NO_CLOSING_TAG)
            sample = QTextDocument()
            sample.setDefaultFont(self._browser.document().defaultFont())
            # A leading paragraph keeps the sample from getting the first-in-document margin.
            sample.setHtml(self._wrap(f"<p>x</p>{opening}x{closing}<p>x</p>"))
            cached = sample.begin().next().blockFormat()
            self._block_formats[opening] = cached
        return cached
