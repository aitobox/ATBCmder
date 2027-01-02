"""Background Markdown pipeline and time-sliced QTextDocument filling.

``QTextDocument.setHtml`` holds the GIL and its cost grows faster than the input (seconds
for 1 MB of HTML), on whichever thread it runs. :func:`load_markdown` therefore does the
reading, rendering and splitting off the GUI thread, and :class:`HtmlDocumentFiller` adds
the resulting slices to the browser a few milliseconds at a time.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable, Optional

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QTextBrowser

from .markdown_renderer import build_full_markdown_html, build_markdown_css, render_markdown
from .panel_job import JobContext

#: Bodies up to this many characters are set in one go; larger ones are sliced.
WHOLE_HTML_LIMIT = 16 * 1024
#: Aimed size of one slice; a slice only ends before a top-level heading or paragraph.
SLICE_CHARS = 4 * 1024
#: GUI-thread time spent on slices per event-loop turn.
SLICE_BUDGET_S = 0.006
#: Source text shown while a large file is still being rendered.
EXCERPT_CHARS = 4 * 1024

_TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)[^>]*?(/?)>")
_VOID_TAGS = frozenset({"br", "hr", "img", "col", "wbr", "input"})
_SLICE_START_TAGS = frozenset({"p", "h1", "h2", "h3", "h4", "h5", "h6"})


@dataclass(frozen=True)
class MarkdownExcerpt:
    """First part of the source, published before rendering starts."""

    text: str


@dataclass(frozen=True)
class LoadedMarkdown:
    """Everything the panel needs to show a file."""

    content: str
    body_html: str
    full_html: str
    css: str
    is_dark: bool
    slices: list[str]
    toc_tokens: list[dict[str, Any]] = field(default_factory=list)
    lines: int = 0
    words: int = 0


def split_html_body(
    body: str, *, slice_chars: int = SLICE_CHARS, check: Callable[[], None] = lambda: None
) -> list[str]:
    """Cut sanitized *body* before top-level headings/paragraphs into slices of about *slice_chars*."""
    slices: list[str] = []
    start = 0
    depth = 0
    for index, match in enumerate(_TAG_RE.finditer(body)):
        if index % 2048 == 0:
            check()
        closing, name, self_closing = match.group(1), match.group(2).lower(), match.group(3)
        if name in _VOID_TAGS or self_closing:
            continue
        if closing:
            depth = max(0, depth - 1)
            continue
        if depth == 0 and name in _SLICE_START_TAGS and match.start() - start >= slice_chars:
            slices.append(body[start:match.start()])
            start = match.start()
        depth += 1
    if start < len(body) or not slices:
        slices.append(body[start:])
    return slices


def render_content(content: str, *, is_dark: bool, title: str, context: JobContext) -> LoadedMarkdown:
    """Render *content*; called on a worker thread."""
    rendered = render_markdown(content, is_dark=is_dark)
    context.check()
    full_html = build_full_markdown_html(rendered.body_html, is_dark=is_dark, title=title)
    small = len(rendered.body_html) <= WHOLE_HTML_LIMIT
    return LoadedMarkdown(
        content=content,
        body_html=rendered.body_html,
        full_html=full_html,
        css=build_markdown_css(is_dark),
        is_dark=is_dark,
        slices=[] if small else split_html_body(rendered.body_html, check=context.check),
        toc_tokens=rendered.toc_tokens,
        lines=content.count("\n") + 1,
        words=sum(1 for _ in re.finditer(r"\b\w+\b", content)),
    )


def load_markdown(
    open_file: Callable[[], BinaryIO], *, is_dark: bool, title: str, context: JobContext
) -> LoadedMarkdown:
    """Read, decode and render a file; called on a worker thread."""
    from atbcmder.utils.encoding_utils import detect_text_encoding

    with open_file() as fh:
        raw = fh.read()
    context.check()
    codec, _ = detect_text_encoding(raw)
    content = raw.decode(codec, errors="replace")
    if len(content) > EXCERPT_CHARS:
        context.publish(MarkdownExcerpt(content[:EXCERPT_CHARS]))
    return render_content(content, is_dark=is_dark, title=title, context=context)


class HtmlDocumentFiller(QObject):
    """Shows a :class:`LoadedMarkdown` in a browser without blocking the event loop."""

    def __init__(self, browser: QTextBrowser) -> None:
        super().__init__(browser)
        self._browser = browser
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._step)
        self._loaded: Optional[LoadedMarkdown] = None
        self._next = 0
        self._on_done: Callable[[], None] = lambda: None
        self._block_formats: dict[str, QTextBlockFormat] = {}

    @property
    def is_running(self) -> bool:
        return self._loaded is not None

    def cancel(self) -> None:
        self._timer.stop()
        self._loaded = None
        self._next = 0

    def fill(self, loaded: LoadedMarkdown, on_done: Callable[[], None]) -> None:
        """Replace the browser's content; *on_done* runs once all of it is in place."""
        self.cancel()
        if not loaded.slices:
            self._browser.setHtml(loaded.full_html)
            on_done()
            return
        self._loaded = loaded
        self._on_done = on_done
        self._block_formats = {}
        self._browser.setHtml(build_full_markdown_html(loaded.slices[0], is_dark=loaded.is_dark))
        self._next = 1
        self._timer.start(0)

    def _step(self) -> None:
        loaded = self._loaded
        if loaded is None:
            return
        deadline = time.perf_counter() + SLICE_BUDGET_S
        while self._next < len(loaded.slices):
            self._append(loaded.slices[self._next], loaded.is_dark)
            self._next += 1
            if time.perf_counter() >= deadline:
                break
        if self._next < len(loaded.slices):
            self._timer.start(0)
            return
        on_done = self._on_done
        self.cancel()
        on_done()

    def _append(self, html: str, is_dark: bool) -> None:
        cursor = QTextCursor(self._browser.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        first_block = cursor.block().blockNumber()
        cursor.insertHtml(build_full_markdown_html(html, is_dark=is_dark))
        # Inserting a fragment drops the block format (margins, heading level) of its first block.
        match = _TAG_RE.match(html)
        if match is not None:
            block = self._browser.document().findBlockByNumber(first_block)
            QTextCursor(block).setBlockFormat(self._block_format(match.group(2).lower(), is_dark))

    def _block_format(self, tag: str, is_dark: bool) -> QTextBlockFormat:
        cached = self._block_formats.get(tag)
        if cached is None:
            sample = QTextDocument()
            sample.setDefaultFont(self._browser.document().defaultFont())
            # A leading paragraph keeps the sample from getting the first-in-document margin.
            sample.setHtml(build_full_markdown_html(f"<p>x</p><{tag}>x</{tag}><p>x</p>", is_dark=is_dark))
            cached = sample.begin().next().blockFormat()
            self._block_formats[tag] = cached
        return cached
