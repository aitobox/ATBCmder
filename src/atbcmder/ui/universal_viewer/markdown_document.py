"""Background Markdown pipeline and time-sliced QTextDocument filling.

:func:`load_markdown` does the reading, rendering and splitting off the GUI thread, and
:class:`HtmlDocumentFiller` adds the resulting slices to the browser a few milliseconds
at a time.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable

from .html_filler import HtmlFiller
from .markdown_renderer import build_full_markdown_html, build_markdown_css, render_markdown
from .panel_job import JobContext
from .preview_images import ImageRef, find_images
from .rst_renderer import RST_EXTENSIONS, render_rst

#: Bodies up to this many characters are set in one go; larger ones are sliced.
WHOLE_HTML_LIMIT = 16 * 1024
#: Aimed size of one slice; a slice only ends before a top-level heading or paragraph.
SLICE_CHARS = 4 * 1024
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
    images: dict[str, ImageRef] = field(default_factory=dict)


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


def render_content(
    content: str, *, is_dark: bool, title: str, context: JobContext, filepath: str = ""
) -> LoadedMarkdown:
    """Render *content*, the text of *filepath*; called on a worker thread."""
    if os.path.splitext(filepath)[1].lower() in RST_EXTENSIONS:
        rendered = render_rst(content, is_dark=is_dark, check=context.check)
    else:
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
        images=find_images(rendered.body_html, filepath, context.check) if filepath else {},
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


class HtmlDocumentFiller(HtmlFiller):
    """Shows a :class:`LoadedMarkdown` in a browser without blocking the event loop."""

    def fill(self, loaded: LoadedMarkdown, zoomed: Callable[[str], str], on_done: Callable[[], None]) -> None:
        """Replace the browser's content; *on_done* runs once all of it is in place.

        *zoomed* adapts the font sizes of a page to the zoom of the panel.
        """
        if not loaded.slices:
            self.cancel()
            self._browser.setHtml(zoomed(loaded.full_html))
            on_done()
            return
        self.fill_slices(
            loaded.slices,
            lambda html: zoomed(build_full_markdown_html(html, is_dark=loaded.is_dark)),
            on_done)
