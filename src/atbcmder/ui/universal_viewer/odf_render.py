"""Text, tables, lists, and pictures of OpenDocument files as HTML for Qt rich text. Qt-free."""
from __future__ import annotations

import base64
import html
import mimetypes
import posixpath
import re
import zipfile
from typing import BinaryIO, Callable, Iterable, Iterator, Optional, Union
from xml.etree.ElementTree import Element

from .odf_styles import DRAW, OFFICE, SVG, TABLE, TEXT, XLINK, OdfError, OdfStyles, pixels, read_member, read_xml

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGES_BYTES = 100 * 1024 * 1024
MAX_TABLE_COLUMNS = 100
MAX_REPEATED_ROWS = 100
MAX_DEPTH = 40
PAGE_CHARS = 2500
_LINK = re.compile(r"(https?://|mailto:)", re.IGNORECASE)
_WORD = re.compile(r"\b\w+\b")
#: Content that is not part of the text.
_SKIPPED = frozenset({
    OFFICE + "annotation", OFFICE + "annotation-end", TEXT + "tracked-changes", OFFICE + "forms",
    TEXT + "sequence-decls", TEXT + "variable-decls", TEXT + "user-field-decls",
})
_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/bmp", "image/svg+xml", "image/webp"})


def _never() -> None:
    return None


def _repeat(node: Element, attribute: str, limit: int) -> int:
    value = node.get(TABLE + attribute, "1")
    return max(1, min(limit, int(value))) if value.isdecimal() else 1


def table_rows(table: Element) -> Iterator[tuple[Element, bool]]:
    """Rows of *table* in order, also those in groups, and whether they are headings."""
    for node in table:
        if node.tag == TABLE + "table-row":
            yield node, False
        elif node.tag == TABLE + "table-header-rows":
            yield from ((row, True) for row, _head in table_rows(node))
        elif node.tag in (TABLE + "table-row-group", TABLE + "table-rows"):
            yield from table_rows(node)


class OdfRenderer:
    """Turns elements of one document into HTML. All text is escaped; links are limited to the web."""

    def __init__(
        self, archive: zipfile.ZipFile, styles: OdfStyles, *, max_image_width: int = 720,
        check: Callable[[], None] = _never,
    ) -> None:
        self.styles = styles
        self.words = 0
        self._archive = archive
        self._max_image_width = max_image_width
        self._check = check
        self._image_budget = MAX_IMAGES_BYTES
        self._notes: list[str] = []
        self._depth = 0

    # -- blocks ------------------------------------------------------------

    def blocks(self, parent: Iterable[Element], *, font_sizes: bool = True) -> Iterator[tuple[str, bool]]:
        """HTML of each paragraph, list, table, or picture, and whether it starts a page."""
        if self._depth >= MAX_DEPTH:
            return
        self._depth += 1
        try:
            page_break = False
            for node in parent:
                self._check()
                if node.tag in _SKIPPED:
                    continue
                if node.tag in (TEXT + "h", TEXT + "p"):
                    before, after = self.styles.breaks(node.get(TEXT + "style-name"))
                    yield self._paragraph(node, font_sizes), before or page_break
                    page_break = after
                elif node.tag == TEXT + "soft-page-break":
                    page_break = True
                elif node.tag == TEXT + "list":
                    yield self._list(node, 1, "", font_sizes), page_break
                    page_break = False
                elif node.tag == TABLE + "table":
                    yield self._table(node), page_break
                    page_break = False
                elif node.tag == DRAW + "frame":
                    yield self._frame(node, font_sizes), page_break
                    page_break = False
                elif len(node):  # sections, indexes, groups, and shapes with text
                    for block, starts_page in self.blocks(node, font_sizes=font_sizes):
                        yield block, starts_page or page_break
                        page_break = False
        finally:
            self._depth -= 1

    def html_of(self, parent: Iterable[Element], *, font_sizes: bool = True) -> str:
        return "".join(block for block, _page in self.blocks(parent, font_sizes=font_sizes))

    def _paragraph(self, node: Element, font_sizes: bool) -> str:
        inner = self._inline(node)
        name = node.get(TEXT + "style-name")
        if node.tag == TEXT + "h":
            level = node.get(TEXT + "outline-level", "1")
            tag = f"h{min(6, max(1, int(level)))}" if level.isdecimal() else "h1"
            css = self.styles.css("paragraph", name, "font-size", "margin-left", "text-indent")
        elif name in ("Title", "Subtitle"):
            tag = "h1" if name == "Title" else "h3"
            css = self.styles.css("paragraph", name, "font-size")
        else:
            tag = "p"
            css = self.styles.css("paragraph", name, *(() if font_sizes else ("font-size",)))
        return f"<{tag}{_style(css)}>{inner or '&nbsp;'}</{tag}>"

    def _list(self, node: Element, level: int, style: str, font_sizes: bool) -> str:
        style = node.get(TEXT + "style-name") or style
        items: list[str] = []
        for item in node:
            if item.tag not in (TEXT + "list-item", TEXT + "list-header"):
                continue
            parts: list[str] = []
            for child in item:
                if child.tag == TEXT + "list":
                    if level < MAX_DEPTH:
                        parts.append(self._list(child, level + 1, style, font_sizes))
                    continue
                if not style and child.tag == TEXT + "p":
                    style = self.styles.list_style_of(child.get(TEXT + "style-name"))
                if child.tag == TEXT + "p":  # a paragraph of its own would leave a gap after the bullet
                    css = self.styles.css("paragraph", child.get(TEXT + "style-name"), "margin-left",
                                          "text-indent", *(() if font_sizes else ("font-size",)))
                    text = self._inline(child)
                    if parts and not parts[-1].startswith("<"):
                        parts.append("<br/>")
                    parts.append(f"<span{_style(css)}>{text}</span>" if css else text)
                else:
                    parts.append(self.html_of([child], font_sizes=font_sizes))
            items.append(f"<li>{''.join(parts)}</li>")
        tag = "ol" if self.styles.is_numbered(style, level) else "ul"
        return f"<{tag}>{''.join(items)}</{tag}>"

    def _table(self, table: Element) -> str:
        rows: list[str] = []
        has_headings = any(heading for _row, heading in table_rows(table))
        for row, heading in table_rows(table):
            heading = heading or (not has_headings and not rows)
            cells: list[str] = []
            count = 0
            for cell in row:
                if cell.tag != TABLE + "table-cell" or count >= MAX_TABLE_COLUMNS:
                    continue
                inner = self.html_of(cell, font_sizes=False)
                if inner.count("<p") == 1 and inner.startswith("<p>") and inner.endswith("</p>"):
                    inner = inner[3:-4]
                spans = "".join(
                    f' {name}="{amount}"' for name, attribute in (
                        ("colspan", "number-columns-spanned"), ("rowspan", "number-rows-spanned"))
                    if (amount := _repeat(cell, attribute, 1000)) > 1)
                repeated = _repeat(cell, "number-columns-repeated", MAX_TABLE_COLUMNS - count)
                if not inner and repeated > 20:
                    repeated = 1  # filler up to the last column of the sheet
                tag = "th" if heading else "td"
                color = self.styles.cell_color(cell.get(TABLE + "style-name"))
                tint = f' bgcolor="{color}"' if color else ""
                cells.append(f"<{tag}{spans}{tint}>{inner}</{tag}>" * repeated)
                count += repeated
            line = f"<tr>{''.join(cells)}</tr>"
            rows.append(line * _repeat(row, "number-rows-repeated", MAX_REPEATED_ROWS if count else 1))
        return f'<table class="doc-table slide-table" border="1" cellspacing="0" cellpadding="5">{"".join(rows)}</table>'

    def _frame(self, frame: Element, font_sizes: bool = True) -> str:
        for node in frame:  # the alternatives come in order of preference
            if node.tag == DRAW + "image":
                if image := self._image(node, pixels(frame.get(SVG + "width"))):
                    return image
            elif node.tag == DRAW + "text-box":
                return self.html_of(node, font_sizes=font_sizes)
            elif node.tag == TABLE + "table":
                return self._table(node)
        title = next((node.text for node in frame if node.tag in (SVG + "title", SVG + "desc") and node.text), "")
        return f"<p><i>{html.escape(title)}</i></p>" if title else ""

    def _image(self, node: Element, width: float) -> str:
        name = posixpath.normpath(node.get(XLINK + "href") or "")
        kind = mimetypes.guess_type(name)[0]
        if kind not in _IMAGE_TYPES:
            return ""
        data = read_member(self._archive, name, min(MAX_IMAGE_BYTES, self._image_budget))
        if not data:
            return ""
        self._image_budget -= len(data)
        shown = min(round(width) or self._max_image_width, self._max_image_width)
        return f'<img src="data:{kind};base64,{base64.b64encode(data).decode("ascii")}" width="{max(8, shown)}"/>'

    # -- text --------------------------------------------------------------

    def _text(self, text: Optional[str]) -> str:
        if not text:
            return ""
        self.words += len(_WORD.findall(text))
        return html.escape(re.sub(r"[ \t\r\n]+", " ", text))

    def _inline(self, node: Element) -> str:
        if self._depth >= MAX_DEPTH:
            return ""
        self._depth += 1
        try:
            parts = [self._text(node.text)]
            for child in node:
                parts.append(self._inline_child(child))
                parts.append(self._text(child.tail))
            return "".join(parts)
        finally:
            self._depth -= 1

    def _inline_child(self, node: Element) -> str:
        tag = node.tag
        if tag in _SKIPPED or not isinstance(tag, str):
            return ""
        if tag == TEXT + "span":
            inner = self._inline(node)
            css = self.styles.css("text", node.get(TEXT + "style-name"))
            return f"<span{_style(css)}>{inner}</span>" if css and inner else inner
        if tag == TEXT + "s":
            count = node.get(TEXT + "c", "1")
            return "&nbsp;" * (min(200, int(count)) if count.isdecimal() else 1)
        if tag == TEXT + "tab":
            return "&nbsp;" * 4
        if tag == TEXT + "line-break":
            return "<br/>"
        if tag == TEXT + "a":
            target, inner = node.get(XLINK + "href") or "", self._inline(node)
            return f'<a href="{html.escape(target)}">{inner}</a>' if _LINK.match(target) else inner
        if tag == TEXT + "note":
            return self._note(node)
        if tag == DRAW + "frame":
            return self._frame(node)
        return self._inline(node)

    def _note(self, node: Element) -> str:
        body = node.find(TEXT + "note-body")
        if body is not None:
            self._notes.append(self.html_of(body, font_sizes=False))
        return f"<sup>[{len(self._notes)}]</sup>"

    def notes(self) -> str:
        """Foot and end notes met so far, as one list."""
        return f"<hr/><ol>{''.join(f'<li>{note}</li>' for note in self._notes)}</ol>" if self._notes else ""


def _style(css: str) -> str:
    return f' style="{css}"' if css else ""


def render_text_document(
    source: Union[str, BinaryIO], *, max_image_width: int = 720, check: Callable[[], None] = _never,
) -> tuple[list[str], int]:
    """Pages of an ``.odt`` file as HTML, and its number of words."""
    with zipfile.ZipFile(source) as archive:
        content = read_xml(archive, "content.xml")
        body = None if content is None else content.find(f"{OFFICE}body/{OFFICE}text")
        if body is None:
            raise OdfError("content.xml")
        renderer = OdfRenderer(
            archive, OdfStyles(read_xml(archive, "styles.xml"), content), max_image_width=max_image_width, check=check)
        pages: list[list[str]] = [[]]
        length = 0
        for block, starts_page in renderer.blocks(body):
            if pages[-1] and (starts_page or length >= PAGE_CHARS):
                pages.append([])
                length = 0
            pages[-1].append(block)
            length += len(re.sub(r"<[^>]*>", "", block))
        pages[-1].append(renderer.notes())
    return ["".join(page) for page in pages if any(page)], renderer.words
