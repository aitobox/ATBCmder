"""DOCX → paginated HTML for the DocumentPanel.

Walks the document body in order and keeps what the old renderer lost:

* numbered and bulleted lists (``<w:numPr>``), including nesting levels;
* ``<w:hyperlink>`` text with its external target or internal bookmark;
* inline images stay inline with the surrounding text instead of being
  forced onto a page of their own, the same image may appear more than once,
  and every image is capped to the viewport width.

Pages break on explicit page breaks, before a Heading 1/Title after enough
text, and after roughly 2000 characters.
"""
from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .html_sanitizer import sanitize_url

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_W = f"{{{W_NS}}}"
_EMU_PER_PX = 9525
PAGE_CHARS = 2000
MAX_IMAGE_BYTES = 20 * 1024 * 1024
_MONO_FONTS = ("consolas", "courier", "mono", "menlo", "monaco")
_ORDERED_FORMATS = {
    "decimal", "decimalZero", "upperRoman", "lowerRoman", "upperLetter", "lowerLetter",
    "ordinal", "cardinalText", "ordinalText", "decimalEnclosedCircle", "ideographDigital",
    "chineseCounting", "japaneseCounting", "koreanCounting", "taiwaneseCounting",
}
_ORDERED_TYPES = {"upperRoman": "I", "lowerRoman": "i", "upperLetter": "A", "lowerLetter": "a"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


@dataclass
class _ListItem:
    level: int
    ordered: bool
    list_type: str
    html: str


@dataclass
class _State:
    pages: list[str] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    chars: int = 0
    words: int = 0
    pending_list: list[_ListItem] = field(default_factory=list)

    def flush_list(self) -> None:
        if self.pending_list:
            self.items.append(_render_list(self.pending_list))
            self.pending_list = []

    def finish_page(self) -> None:
        self.flush_list()
        if self.items:
            self.pages.append("".join(self.items))
            self.items = []
            self.chars = 0


def _render_list(entries: list[_ListItem]) -> str:
    """Nest consecutive list paragraphs into <ul>/<ol> by their level."""
    out: list[str] = []
    stack: list[str] = []  # closing tags of open lists
    for entry in entries:
        tag = "ol" if entry.ordered else "ul"
        while len(stack) > entry.level + 1:
            out.append(stack.pop())
        while len(stack) < entry.level + 1:
            type_attr = f' type="{entry.list_type}"' if entry.list_type else ""
            out.append(f"<{tag}{type_attr}>")
            stack.append(f"</{tag}>")
        out.append(f"<li>{entry.html}</li>")
    while stack:
        out.append(stack.pop())
    return "".join(out)


class DocxRenderer:
    """Renders a python-docx ``Document`` into page HTML strings."""

    def __init__(self, doc: Any, *, max_image_width: int = 800) -> None:
        self.doc = doc
        self.max_image_width = max(64, max_image_width)
        self._image_cache: dict[str, Optional[tuple[str, int]]] = {}
        self._num_formats: dict[tuple[str, int], str] = self._read_numbering()
        self._footnotes: dict[str, str] = self._read_footnotes()
        self._used_footnotes: list[tuple[int, str]] = []
        self._footnote_numbers: dict[str, int] = {}

    # -- footnotes ---------------------------------------------------------

    def _read_footnotes(self) -> dict[str, str]:
        """Parse ``word/footnotes.xml`` if present in the DOCX OPC package."""
        notes: dict[str, str] = {}
        part = getattr(self.doc, "part", None)
        if part is None:
            return notes

        fn_blob: Optional[bytes] = None
        # Check direct relationships first
        rels = getattr(part, "rels", None)
        if rels:
            for rel in rels.values():
                if getattr(rel, "is_external", False):
                    continue
                reltype = (getattr(rel, "reltype", "") or "").lower()
                if "footnotes" in reltype:
                    target = getattr(rel, "target_part", None)
                    blob = getattr(target, "blob", None)
                    if blob:
                        fn_blob = bytes(blob)
                        break

        # Fallback: scan package parts for /word/footnotes.xml
        if fn_blob is None:
            pkg = getattr(part, "package", None)
            for p in getattr(pkg, "parts", []) or []:
                if str(getattr(p, "partname", "")).lower().endswith("/footnotes.xml"):
                    blob = getattr(p, "blob", None)
                    if blob:
                        fn_blob = bytes(blob)
                        break

        if not fn_blob:
            return notes

        import defusedxml.ElementTree as ET
        try:
            root = ET.fromstring(fn_blob)
        except Exception:  # malformed footnotes.xml; render document without footnotes
            return notes

        for fn in root.findall(f"{_W}footnote"):
            fn_id = fn.get(f"{_W}id")
            fn_type = (fn.get(f"{_W}type") or "").lower()
            if not fn_id or fn_type in ("separator", "continuationseparator"):
                continue
            texts = [t.text for t in fn.iter(f"{_W}t") if t.text]
            joined = "".join(texts).strip()
            if joined:
                notes[fn_id] = joined
        return notes

    def _register_footnote_ref(self, fn_id: str) -> str:
        """Register a footnote reference and return its linked superscript HTML."""
        if fn_id not in self._footnotes:
            return ""
        if fn_id not in self._footnote_numbers:
            num = len(self._used_footnotes) + 1
            self._footnote_numbers[fn_id] = num
            self._used_footnotes.append((num, fn_id))
        num = self._footnote_numbers[fn_id]
        safe_id = html.escape(fn_id, quote=True)
        return f'<sup class="footnote-ref"><a name="fnref_{safe_id}"></a><a href="#fn_{safe_id}">[{num}]</a></sup>'

    # -- numbering ---------------------------------------------------------

    def _read_numbering(self) -> dict[tuple[str, int], str]:
        """Map (numId, ilvl) → numFmt from the numbering part, if any."""
        formats: dict[tuple[str, int], str] = {}
        try:
            numbering = self.doc.part.numbering_part.element
        except (AttributeError, KeyError, NotImplementedError):
            return formats
        abstract: dict[str, dict[int, str]] = {}
        for abs_num in numbering.findall(f"{_W}abstractNum"):
            levels: dict[int, str] = {}
            for lvl in abs_num.findall(f"{_W}lvl"):
                fmt = lvl.find(f"{_W}numFmt")
                levels[int(lvl.get(f"{_W}ilvl", "0"))] = fmt.get(f"{_W}val", "") if fmt is not None else ""
            abstract[abs_num.get(f"{_W}abstractNumId", "")] = levels
        for num in numbering.findall(f"{_W}num"):
            ref = num.find(f"{_W}abstractNumId")
            if ref is None:
                continue
            for ilvl, fmt in abstract.get(ref.get(f"{_W}val", ""), {}).items():
                formats[(num.get(f"{_W}numId", ""), ilvl)] = fmt
        return formats

    def _style_num_pr(self, p_elem: Any) -> tuple[Optional[Any], int]:
        """numPr inherited from the paragraph style chain ("List Bullet 2" etc.)."""
        from docx.text.paragraph import Paragraph
        try:
            style = Paragraph(p_elem, self.doc).style
        except (KeyError, AttributeError, ValueError):
            return None, 0
        depth = 0
        while style is not None and depth < 10:
            num_pr = style.element.find(f"{_W}pPr/{_W}numPr")
            if num_pr is not None:
                # "List Bullet 2/3" styles signal nesting by name when ilvl is absent.
                match = re.search(r"(\d)$", style.name or "")
                return num_pr, (int(match.group(1)) - 1 if match else 0)
            style = style.base_style
            depth += 1
        return None, 0

    def _list_info(self, p_elem: Any) -> Optional[tuple[int, bool, str]]:
        num_pr = p_elem.find(f"{_W}pPr/{_W}numPr")
        name_level = 0
        if num_pr is None:
            num_pr, name_level = self._style_num_pr(p_elem)
        if num_pr is None:
            return None
        num_id_el = num_pr.find(f"{_W}numId")
        num_id = num_id_el.get(f"{_W}val", "") if num_id_el is not None else ""
        if num_id in ("", "0"):
            return None  # numId 0 explicitly removes numbering
        ilvl_el = num_pr.find(f"{_W}ilvl")
        level = int(ilvl_el.get(f"{_W}val", "0")) if ilvl_el is not None else name_level
        fmt = self._num_formats.get((num_id, level)) or self._num_formats.get((num_id, 0), "bullet")
        return min(level, 8), fmt in _ORDERED_FORMATS, _ORDERED_TYPES.get(fmt, "")

    # -- images --------------------------------------------------------------

    def _image(self, r_id: str) -> Optional[tuple[str, int]]:
        """(data URI, natural width px) for relationship *r_id*; cached per id."""
        if r_id in self._image_cache:
            return self._image_cache[r_id]
        result: Optional[tuple[str, int]] = None
        part = getattr(getattr(self.doc, "part", None), "related_parts", {}).get(r_id)
        blob = getattr(part, "blob", None)
        if blob and len(blob) <= MAX_IMAGE_BYTES:
            content_type = getattr(part, "content_type", "image/png") or "image/png"
            uri = f"data:{content_type};base64,{base64.b64encode(blob).decode('ascii')}"
            width = 0
            try:
                from PySide6.QtGui import QImage
                width = QImage.fromData(blob).width()
            except Exception:  # Unknown format: let the extent decide.
                width = 0
            result = (uri, width)
        self._image_cache[r_id] = result
        return result

    def _image_tags(self, node: Any) -> list[str]:
        tags: list[str] = []
        for drawing in node.xpath(".//*[local-name()='drawing' or local-name()='pict']"):
            extent = drawing.xpath(".//*[local-name()='extent']")
            extent_px = int(int(extent[0].get("cx", "0")) / _EMU_PER_PX) if extent else 0
            for blip in drawing.xpath(".//*[local-name()='blip' or local-name()='imagedata']"):
                r_id = _rel_id(blip)
                image = self._image(r_id) if r_id else None
                if image is None:
                    continue
                uri, natural = image
                width = min(extent_px or natural or self.max_image_width, self.max_image_width)
                tags.append(f'<img src="{html.escape(uri, quote=True)}" width="{width}"/>')
        return tags

    # -- runs and paragraphs -------------------------------------------------

    def _run_html(self, run_elem: Any, state: _State) -> tuple[str, bool]:
        """HTML of one ``<w:r>`` and whether it holds a page break."""
        from docx.text.run import Run
        run = Run(run_elem, None)
        page_break = bool(run_elem.xpath(
            ".//*[local-name()='br' and @*[local-name()='type']='page']"
        ))
        parts: list[str] = []
        text = run.text
        if text:
            state.words += len(re.findall(r"\b\w+\b", text))
            state.chars += len(text)
            escaped = html.escape(text).replace("\n", "<br/>").replace("\t", "&emsp;")
            if run.bold:
                escaped = f"<b>{escaped}</b>"
            if run.italic:
                escaped = f"<i>{escaped}</i>"
            if run.underline:
                escaped = f"<u>{escaped}</u>"
            font = (run.font.name or "").lower() if run.font is not None else ""
            if any(mono in font for mono in _MONO_FONTS):
                escaped = f"<code>{escaped}</code>"
            parts.append(escaped)
        for fn_ref in run_elem.findall(f"{_W}footnoteReference"):
            fn_id = fn_ref.get(f"{_W}id")
            if fn_id:
                ref_html = self._register_footnote_ref(fn_id)
                if ref_html:
                    parts.append(ref_html)
        parts.extend(self._image_tags(run_elem))
        return "".join(parts), page_break

    def _hyperlink_target(self, link: Any) -> Optional[str]:
        anchor = link.get(f"{_W}anchor")
        if anchor:
            return "#" + anchor
        r_id = link.get(f"{{{R_NS}}}id")
        if not r_id:
            return None
        rel = getattr(getattr(self.doc, "part", None), "rels", {}).get(r_id)
        target = getattr(rel, "target_ref", None) if rel is not None else None
        return sanitize_url(target) if target else None

    def _paragraph_html(self, p_elem: Any, state: _State) -> tuple[str, bool]:
        """Inline HTML of a paragraph and whether a page break was found."""
        parts: list[str] = []
        page_break = False
        for child in p_elem:
            name = _local(child.tag)
            if name == "r":
                chunk, brk = self._run_html(child, state)
                parts.append(chunk)
                page_break = page_break or brk
            elif name == "hyperlink":
                inner: list[str] = []
                for run_elem in child.findall(f"{_W}r"):
                    chunk, brk = self._run_html(run_elem, state)
                    inner.append(chunk)
                    page_break = page_break or brk
                target = self._hyperlink_target(child)
                text = "".join(inner)
                parts.append(f'<a href="{html.escape(target, quote=True)}">{text}</a>' if target else text)
            elif name in ("ins", "smartTag", "customXml", "fldSimple"):
                for run_elem in child.iter(f"{_W}r"):
                    chunk, brk = self._run_html(run_elem, state)
                    parts.append(chunk)
                    page_break = page_break or brk
            elif name == "bookmarkStart":
                bookmark = child.get(f"{_W}name")
                if bookmark:
                    parts.append(f'<a name="{html.escape(bookmark, quote=True)}"></a>')
        return "".join(parts), page_break

    def _style_name(self, p_elem: Any) -> str:
        from docx.text.paragraph import Paragraph
        try:
            style = Paragraph(p_elem, self.doc).style
            return (style.name or "").lower() if style is not None else ""
        except (KeyError, AttributeError, ValueError):
            return ""

    def _render_paragraph(self, p_elem: Any, state: _State) -> None:
        style_name = self._style_name(p_elem)
        if p_elem.find(f"{_W}pPr/{_W}pageBreakBefore") is not None:
            state.finish_page()
        if ("heading 1" in style_name or style_name == "title") and state.chars > 300:
            state.finish_page()

        inner, page_break = self._paragraph_html(p_elem, state)
        list_info = self._list_info(p_elem)
        if list_info is not None and inner.strip():
            level, ordered, list_type = list_info
            top = next((it for it in state.pending_list if it.level == 0), None)
            if level == 0 and top is not None and top.ordered != ordered:
                state.flush_list()  # a bulleted list followed by a numbered one
            state.pending_list.append(_ListItem(level, ordered, list_type, inner))
        else:
            state.flush_list()
            if inner.strip():
                state.items.append(_wrap_block(inner, style_name))
        if page_break:
            state.finish_page()
        elif state.chars >= PAGE_CHARS:
            state.finish_page()

    def _render_table(self, tbl_elem: Any, state: _State) -> None:
        """Render a DOCX table honoring both horizontal (gridSpan) and vertical (vMerge) cell merges."""
        state.flush_list()
        tr_elems = tbl_elem.findall(f"{_W}tr")
        if not tr_elems:
            return

        # Pre-pass: build cell descriptors with accurate rowspan and colspan.
        grid_rows: list[list[dict[str, Any]]] = []
        active_vmerge: dict[int, dict[str, Any]] = {}

        for r_idx, tr_elem in enumerate(tr_elems):
            cell_tag = "th" if r_idx == 0 else "td"
            row_cells: list[dict[str, Any]] = []
            col_cursor = 0
            for tc in tr_elem.findall(f"{_W}tc"):
                tc_pr = tc.find(f"{_W}tcPr")
                span_el = tc_pr.find(f"{_W}gridSpan") if tc_pr is not None else None
                try:
                    colspan = max(1, int(span_el.get(f"{_W}val", "1"))) if span_el is not None else 1
                except ValueError:
                    colspan = 1

                vmerge_el = tc_pr.find(f"{_W}vMerge") if tc_pr is not None else None
                vmerge_val = (vmerge_el.get(f"{_W}val", "") or "").lower() if vmerge_el is not None else None

                content = "".join(
                    f"<p>{self._paragraph_html(p, state)[0]}</p>" for p in tc.findall(f"{_W}p")
                )

                if vmerge_el is not None and vmerge_val != "restart":
                    # Continue vertical merge from the originating cell above
                    origin = active_vmerge.get(col_cursor)
                    if origin is not None:
                        origin["rowspan"] += 1
                        col_cursor += colspan
                        continue
                    # Orphan continue cell without restart above: render normally

                cell_desc: dict[str, Any] = {
                    "tag": cell_tag,
                    "colspan": colspan,
                    "rowspan": 1,
                    "content": content,
                }
                row_cells.append(cell_desc)

                if vmerge_el is not None and vmerge_val == "restart":
                    for c in range(col_cursor, col_cursor + colspan):
                        active_vmerge[c] = cell_desc
                else:
                    for c in range(col_cursor, col_cursor + colspan):
                        active_vmerge.pop(c, None)

                col_cursor += colspan
            grid_rows.append(row_cells)

        rows_html: list[str] = ["<table>"]
        for row_cells in grid_rows:
            cells_html: list[str] = []
            for cell in row_cells:
                attrs = ""
                if cell["colspan"] > 1:
                    attrs += f' colspan="{cell["colspan"]}"'
                if cell["rowspan"] > 1:
                    attrs += f' rowspan="{cell["rowspan"]}"'
                cells_html.append(f'<{cell["tag"]}{attrs}>{cell["content"]}</{cell["tag"]}>')
            rows_html.append("<tr>" + "".join(cells_html) + "</tr>")
        rows_html.append("</table>")
        state.items.append("".join(rows_html))
        if state.chars >= PAGE_CHARS:
            state.finish_page()

    def _render_footnotes_section(self) -> str:
        """Render all referenced footnotes as a linked section at the end of the document."""
        if not self._used_footnotes:
            return ""
        items: list[str] = []
        for _num, fn_id in self._used_footnotes:
            text = html.escape(self._footnotes.get(fn_id, ""))
            safe_id = html.escape(fn_id, quote=True)
            items.append(
                f'<li><a name="fn_{safe_id}"></a>'
                f'{text} <a href="#fnref_{safe_id}" class="footnote-back">↩</a></li>'
            )
        return '<div class="doc-footnotes"><hr/><ol>' + "".join(items) + "</ol></div>"

    def render(self) -> tuple[list[str], int]:
        state = _State()
        for elem in self.doc.element.body:
            name = _local(elem.tag)
            if name == "p":
                self._render_paragraph(elem, state)
            elif name == "tbl":
                self._render_table(elem, state)
        fn_html = self._render_footnotes_section()
        if fn_html:
            state.flush_list()
            state.items.append(fn_html)
        state.finish_page()
        return state.pages, state.words


def _wrap_block(inner: str, style_name: str) -> str:
    if style_name == "title":
        return f"<h1>{inner}</h1>"
    match = re.search(r"heading\s*([1-6])", style_name)
    if match:
        lvl = min(6, int(match.group(1)) + 1)
        return f"<h{lvl}>{inner}</h{lvl}>"
    if "quote" in style_name:
        return f"<blockquote><p>{inner}</p></blockquote>"
    if "code" in style_name or "macro" in style_name:
        return f"<pre><code>{inner}</code></pre>"
    return f"<p>{inner}</p>"


def _rel_id(elem: Any) -> Optional[str]:
    for key, value in elem.attrib.items():
        if key.endswith("}embed") or key.endswith("}id") or key in ("embed", "id"):
            return str(value)
    return None


_HEADING_TAG_RE = re.compile(r"<(h([1-6]))(\b[^>]*)>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
_STRIP_TAG_RE = re.compile(r"<[^>]+>")


def extract_and_anchor_headings(
    pages: list[str],
) -> tuple[list[str], list[tuple[int, str, str]]]:
    """Inject ``<a name="doc_heading_N"></a>`` before each H1–H6 and return heading outline.

    Returns ``(anchored_pages, headings)`` where each heading entry is
    ``(level: int 1..6, plain_text: str, anchor_name: str)``.
    """
    headings: list[tuple[int, str, str]] = []
    anchored_pages: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        tag = match.group(1)
        level = int(match.group(2))
        attrs = match.group(3)
        inner = match.group(4)
        plain = html.unescape(_STRIP_TAG_RE.sub("", inner)).strip()
        if not plain:
            return match.group(0)
        anchor = f"doc_heading_{len(headings)}"
        headings.append((level, plain, anchor))
        # Place the anchor at the end of the heading so Qt's rich-text engine
        # does not split the first character of the heading into its own span.
        return f'<{tag}{attrs}>{inner}<a name="{anchor}"></a></{tag}>'

    for page_html in pages:
        anchored_pages.append(_HEADING_TAG_RE.sub(_replace, page_html))
    return anchored_pages, headings
