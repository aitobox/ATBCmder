"""Cuts sanitized HTML into slices that a text browser can take one at a time. Qt-free.

A slice normally ends before a top-level heading or paragraph. A list, table or block of
code that is long enough to stall the window by itself is cut inside: the slice closes the
open elements, and the next one starts with :data:`CONTINUED` and opens them again.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Callable, Iterable

#: Aimed size of one slice.
SLICE_CHARS = 4 * 1024
#: From this size on, a slice also ends inside an element.
OVERSIZE_CHARS = 16 * 1024
#: Starts a slice that goes on inside the element the previous slice ended in.
CONTINUED = "<!--continued-->"

_TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)[^>]*?(/?)>")
_VOID_TAGS = frozenset({"br", "hr", "img", "col", "wbr", "input"})
_SLICE_START_TAGS = frozenset({"p", "h1", "h2", "h3", "h4", "h5", "h6"})
_BLOCK_TAGS = _SLICE_START_TAGS | {"ul", "ol", "li", "table", "tr", "blockquote", "pre", "div", "dl", "dt"}
#: Nothing is cut before a child of these.
_WHOLE = frozenset({"li", "tr", "td", "th", "thead", "dt", "dd", "pre", "code", "p", "caption"})
#: Text is cut only where nothing else is open.
_TEXT_PARENTS = frozenset({"pre", "code", "p", "div", "blockquote"})
_SPACE_RE = re.compile(r"\s")
_START_ATTR_RE = re.compile(r'\sstart="\d+"')

_SPAN_ATTR_RE = re.compile(r'\s(?:row|col)span="')
_ROW_RE = re.compile(r"<tr\b[^>]*>.*?</tr>", re.DOTALL)
_CELL_RE = re.compile(r"<(t[dh])\b([^>]*)>(.*?)</\1>", re.DOTALL)
_ANY_TAG_RE = re.compile(r"<[^>]*>")
_WIDTHS_RE = re.compile(r'<table [^>]*?data-widths="([\d,]+)"')
#: Longer cells wrap anyway, so they do not make their column any wider.
_WIDEST_CELL = 60

_PRE_RE = re.compile(r"<pre\b.*?</pre>", re.DOTALL)
_TEXT_BLOCK_RE = re.compile(r"</?(?:p|h[1-6]|ul|ol|li|table|tr|td|th|blockquote|pre|div|dl|dt|dd|hr|br)\b[^>]*>")
_BLANKS_RE = re.compile(r"[ \t\r\n]+")


@dataclass
class _Open:
    name: str
    tag: str
    #: Cells span rows or columns, so the rows belong together.
    whole: bool = False
    #: Number of the next item of an ordered list.
    number: int = 1

    def reopened(self) -> str:
        if self.name != "ol":
            return self.tag
        return _START_ATTR_RE.sub("", self.tag)[:-1] + f' start="{self.number}">'


class HtmlSlicer:
    """Cuts markup that may arrive in pieces; a piece must not end inside a tag."""

    def __init__(
        self, slice_chars: int = SLICE_CHARS, *, oversize_chars: int = OVERSIZE_CHARS,
        check: Callable[[], None] = lambda: None,
    ) -> None:
        self._slice_chars = slice_chars
        self._oversize = max(oversize_chars, slice_chars)
        self._check = check
        self._rest = ""
        self._prefix = ""
        self._stack: list[_Open] = []
        self._is_empty = True

    @property
    def held_back(self) -> int:
        """Length of the markup that is not in a slice yet."""
        return len(self._rest)

    def feed(self, markup: str) -> list[str]:
        """The slices that are complete after *markup*."""
        scanned = len(self._rest)
        body = self._rest + _with_column_widths(markup, self._oversize)
        slices: list[str] = []
        start, text_start = 0, scanned
        for index, match in enumerate(_TAG_RE.finditer(body, scanned)):
            if index % 2048 == 0:
                self._check()
            while (place := self._place_in_text(body, start, text_start, match.start())) > 0:
                slices.append(self._cut_inside(body[start:place]))
                start = text_start = place
            text_start = match.end()
            name = match.group(2).lower()
            if name in _VOID_TAGS or match.group(3):
                continue
            if match.group(1):
                self._close(name)
                continue
            if name in _BLOCK_TAGS:
                if self._stack and self._stack[-1].name == "p":
                    self._stack.pop()  # a block ends the paragraph before it
                size = match.start() - start
                if not self._stack:
                    if size >= (self._slice_chars if name in _SLICE_START_TAGS else self._oversize):
                        slices.append(self._prefix + body[start:match.start()])
                        self._prefix, start = "", match.start()
                elif size >= self._oversize and not any(e.whole or e.name in _WHOLE for e in self._stack):
                    slices.append(self._cut_inside(body[start:match.start()]))
                    start = match.start()
            self._open(name, match.group(0), body, match.end())
        self._rest = body[start:]
        self._is_empty = self._is_empty and not slices
        return slices

    def finish(self) -> list[str]:
        """The last slice; an empty document has one, too."""
        last, self._rest, self._prefix = self._prefix + self._rest, "", ""
        return [_with_widths_in_first_row(last)] if last or self._is_empty else []

    def _open(self, name: str, tag: str, body: str, position: int) -> None:
        if name == "li" and self._stack:
            self._stack[-1].number += 1
        element = _Open(name, tag)
        if name == "ol" and (numbered := _START_ATTR_RE.search(tag)):
            element.number = int(numbered[0].split('"')[1])
        elif name == "table":
            element.whole = _SPAN_ATTR_RE.search(body, position, _end_of_table(body, position)) is not None
        self._stack.append(element)

    def _close(self, name: str) -> None:
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index].name == name:
                del self._stack[index:]
                return

    def _place_in_text(self, body: str, start: int, text_start: int, text_end: int) -> int:
        """Where to cut the text between two tags, or -1."""
        earliest = max(text_start, start + self._oversize)
        if earliest >= text_end or not self._stack or any(e.name not in _TEXT_PARENTS for e in self._stack):
            return -1
        if any(e.name == "pre" for e in self._stack):
            return body.find("\n", earliest, text_end - 1) + 1
        space = _SPACE_RE.search(body, earliest, text_end - 1)
        return space.end() if space is not None else -1

    def _cut_inside(self, content: str) -> str:
        """The slice with *content*, closed; the next one opens the same elements again."""
        if any(e.name == "pre" for e in self._stack):
            content = content.removesuffix("\n")  # the next slice starts on a new line anyway
        closing = "".join(f"</{e.name}>" for e in reversed(self._stack))
        cut = _with_widths_in_first_row(self._prefix + content + closing)
        self._prefix = CONTINUED + "".join(e.reopened() for e in self._stack)
        return cut


def split_html_body(
    body: str, *, slice_chars: int = SLICE_CHARS, check: Callable[[], None] = lambda: None
) -> list[str]:
    """Cut the whole sanitized *body* into slices of about *slice_chars*."""
    slicer = HtmlSlicer(slice_chars, check=check)
    return slicer.feed(body) + slicer.finish()


def _end_of_table(body: str, position: int) -> int:
    end = body.find("</table>", position)
    return len(body) if end < 0 else end


def _with_column_widths(body: str, oversize: int) -> str:
    """Note the column widths of tables that will be cut, so that all their parts line up."""
    out: list[str] = []
    done = 0
    start = body.find("<table")
    while start >= 0:
        end = _end_of_table(body, start)
        if end - start >= oversize and body.find("<table", start + 1, end) < 0 \
                and not _SPAN_ATTR_RE.search(body, start, end):
            widths: list[int] = []
            for row in _ROW_RE.finditer(body, start, end):
                for column, cell in enumerate(_CELL_RE.finditer(row[0])):
                    length = min(_WIDEST_CELL, max(3, len(_ANY_TAG_RE.sub("", cell[3]))))
                    if column == len(widths):
                        widths.append(length)
                    widths[column] = max(widths[column], length)
            total = sum(widths) or 1
            percent = ",".join(str(max(1, width * 100 // total)) for width in widths)
            out += [body[done:start], f'<table width="100%" data-widths="{percent}"']
            done = start + len("<table")
        start = body.find("<table", end)
    return "".join(out) + body[done:] if out else body


def _with_widths_in_first_row(markup: str) -> str:
    """Give the cells in the first row of a measured table their widths."""
    table = _WIDTHS_RE.search(markup)
    row = _ROW_RE.search(markup, table.end()) if table is not None else None
    if table is None or row is None:
        return markup
    widths = iter(table[1].split(","))
    cells = _CELL_RE.sub(
        lambda cell: f'<{cell[1]}{cell[2]} width="{next(widths, "1")}%">{cell[3]}</{cell[1]}>', row[0])
    return markup[:row.start()] + cells + markup[row.end():]


def slices_to_text(slices: Iterable[str], check: Callable[[], None] = lambda: None) -> str:
    """About the text a browser shows for *slices*: one line for each block, blanks collapsed."""
    lines: list[str] = []
    for markup in slices:
        check()
        done = 0
        for code in _PRE_RE.finditer(markup):
            _add_lines(lines, markup[done:code.start()])
            lines.append(html.unescape(_ANY_TAG_RE.sub("", code[0])))
            done = code.end()
        _add_lines(lines, markup[done:])
    return "\n".join(lines)


def _add_lines(lines: list[str], markup: str) -> None:
    for text in _TEXT_BLOCK_RE.split(markup):
        line = _BLANKS_RE.sub(" ", html.unescape(_ANY_TAG_RE.sub("", text))).strip()
        if line:
            lines.append(line)
