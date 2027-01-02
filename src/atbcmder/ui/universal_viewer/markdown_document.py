"""Background Markdown pipeline: reading, rendering and cutting into parts, off the GUI thread.

A long document is shown in parts of about :data:`PART_CHARS`, because the time Qt needs to
lay text out, and to do it again after a resize, grows with all of the text it holds.
The first part is published while the rest is still being rendered.
"""
from __future__ import annotations

import html
import os
import re
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable

from .html_slices import HtmlSlicer
from .markdown_renderer import build_full_markdown_html, build_markdown_css, render_markdown
from .panel_job import JobContext
from .preview_images import MAX_IMAGES, ImageRef, find_images
from .rst_renderer import RST_EXTENSIONS, render_rst

#: HTML shown at a time. A file of about 1 MB is still one part.
PART_CHARS = 1_000_000
#: Bodies up to this many characters are set in one go; larger ones are sliced.
WHOLE_HTML_LIMIT = 16 * 1024
#: Source text shown while a large file is still being rendered.
EXCERPT_CHARS = 4 * 1024
#: Longer texts appear piece by piece.
STREAMED_CHARS = 64 * 1024

_ANCHOR_RE = re.compile(r'<[a-zA-Z][^<>]*?\s(?:id|name)="([^"<>]*)"')


@dataclass(frozen=True)
class MarkdownExcerpt:
    """First part of the source, published before rendering starts."""

    text: str


@dataclass
class PreviewPart:
    """A stretch of the document that is shown at a time."""

    slices: list[str]
    #: 0-based source line it starts on.
    line: int = 0


@dataclass(frozen=True)
class PreviewPiece:
    """More slices for part number *part*, published while the document is being rendered."""

    part: int
    line: int
    slices: list[str]
    images: dict[str, ImageRef]


@dataclass(frozen=True)
class LoadedMarkdown:
    """Everything the panel needs to show a file."""

    content: str
    body_html: str
    full_html: str
    css: str
    is_dark: bool
    parts: list[PreviewPart]
    #: Part and slice of every anchor; empty when there is only one part.
    anchors: dict[str, tuple[int, int]] = field(default_factory=dict)
    toc_tokens: list[dict[str, Any]] = field(default_factory=list)
    lines: int = 0
    words: int = 0
    images: dict[str, ImageRef] = field(default_factory=dict)


class _PartBuilder:
    """Collects the rendered pieces into parts, and publishes them if the text is long."""

    def __init__(self, content: str, filepath: str, context: JobContext) -> None:
        self.parts = [PreviewPart([])]
        self.images: dict[str, ImageRef] = {}
        self._content = content
        self._filepath = filepath
        self._context = context
        self._slicer = HtmlSlicer(check=context.check)
        self._streamed = len(content) > STREAMED_CHARS
        self._in_part = 0
        self._produced = 0
        self._consumed = 0
        #: Markup taken so far, how much of it is in slices, and the lines that some of its places come from.
        self._taken = 0
        self._sliced = 0
        self._places: list[tuple[int, int]] = []

    def add(self, markup: str, line: int, consumed: int) -> None:
        """Take the HTML of the source between the last call's *consumed* and this one's."""
        self._context.check_and_yield()
        if self._filepath and len(self.images) < MAX_IMAGES:
            self.images.update(find_images(markup, self._filepath, self._context.check))
        slices = self._slicer.feed(markup)
        self._places.append((self._taken, line))
        self._taken += len(markup)
        lines = self._content.count("\n", self._consumed, consumed)
        self._consumed = max(self._consumed, consumed)
        self._places.append((self._taken, line + lines))
        self._place(slices, consumed)

    def finish(self) -> None:
        self._place(self._slicer.finish(), len(self._content))

    def _line_at(self, offset: float) -> int:
        """The source line that the markup at *offset* comes from."""
        while len(self._places) > 2 and self._places[1][0] <= offset:
            del self._places[0]  # offsets only grow
        (start, first), (end, last) = self._places[0], self._places[min(1, len(self._places) - 1)]
        share = (offset - start) / (end - start) if end > start else 0.0
        return first + int((last - first) * min(1.0, share))

    def _place(self, slices: list[str], consumed: int) -> None:
        start, self._sliced = self._sliced, self._taken - self._slicer.held_back
        size = sum(map(len, slices))
        self._produced += size
        # A last part that would be short is joined to the one before it.
        later = (len(self._content) - consumed) * self._produced / max(1, consumed)
        done = 0
        fresh: list[str] = []
        for markup in slices:
            if self._in_part >= PART_CHARS and size - done + later > PART_CHARS / 3:
                self._publish(fresh)
                fresh = []
                self.parts.append(PreviewPart(
                    [], self._line_at(start + (self._sliced - start) * done / size)))
                self._in_part = 0
            self.parts[-1].slices.append(markup)
            fresh.append(markup)
            self._in_part += len(markup)
            done += len(markup)
        self._publish(fresh)

    def _publish(self, slices: list[str]) -> None:
        if self._streamed and slices:
            self._context.publish(PreviewPiece(
                len(self.parts) - 1, self.parts[-1].line, slices, dict(self.images)))


def _find_anchors(parts: list[PreviewPart], check: Callable[[], None]) -> dict[str, tuple[int, int]]:
    found: dict[str, tuple[int, int]] = {}
    for number, part in enumerate(parts):
        for index, markup in enumerate(part.slices):
            check()
            for match in _ANCHOR_RE.finditer(markup):
                found.setdefault(html.unescape(match.group(1)), (number, index))
    return found


def _count_words(content: str, check: Callable[[], None]) -> int:
    words = 0
    for index, _match in enumerate(re.finditer(r"\b\w+\b", content)):
        if index % 4096 == 0:
            check()
        words += 1
    return words


def render_content(
    content: str, *, is_dark: bool, title: str, context: JobContext, filepath: str = ""
) -> LoadedMarkdown:
    """Render *content*, the text of *filepath*; called on a worker thread.

    A long text is published as :class:`PreviewPiece` objects while it is being rendered.
    """
    builder = _PartBuilder(content, filepath, context)
    if os.path.splitext(filepath)[1].lower() in RST_EXTENSIONS:
        rendered = render_rst(content, is_dark=is_dark, check=context.check)
        builder.add(rendered.body_html, 0, len(content))
    else:
        rendered = render_markdown(
            content, is_dark=is_dark, on_piece=builder.add, check=context.check_and_yield)
    if len(rendered.body_html) <= WHOLE_HTML_LIMIT and len(content) <= STREAMED_CHARS:
        builder.parts = [PreviewPart([rendered.body_html])]
    else:
        builder.finish()
    context.check()
    return LoadedMarkdown(
        content=content,
        body_html=rendered.body_html,
        full_html=build_full_markdown_html(rendered.body_html, is_dark=is_dark, title=title),
        css=build_markdown_css(is_dark),
        is_dark=is_dark,
        parts=builder.parts,
        anchors=_find_anchors(builder.parts, context.check) if len(builder.parts) > 1 else {},
        toc_tokens=rendered.toc_tokens,
        lines=content.count("\n") + 1,
        words=_count_words(content, context.check),
        images=builder.images,
    )


def load_markdown(
    open_file: Callable[[], BinaryIO], *, is_dark: bool, title: str, context: JobContext, filepath: str = ""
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
    return render_content(content, is_dark=is_dark, title=title, context=context, filepath=filepath)
