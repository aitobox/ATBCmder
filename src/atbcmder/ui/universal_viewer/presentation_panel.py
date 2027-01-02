"""PresentationPanel — Slide card reader for PPTX and PPT files."""
from __future__ import annotations

import base64
import bisect
import html
import logging
import os
import re
import stat
import threading
import zipfile
from typing import Any, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QThreadPool, QTimer, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QKeySequence, QShortcut

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.utils import _is_dark_mode
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .footer_bar import CenteredFooterBar
from .iwork_quicklook import (
    QlmanageRunnable,
    QuickLookPreviewWidget,
    cleanup_temp_dir,
    extract_iwork_preview,
    is_qlmanage_available,
    missing_iwork_preview_message,
)
from atbcmder.platform.capabilities import feature_available
from .office_odf import (
    PptxChartData,
    extract_pptx_charts_and_smartart,
    parse_odp_slides,
)
from .ooxml_open import open_presentation
from .pagination_capsule import PaginationCapsule
from .search_bar import ViewerSearchBar
from .viewer_palette import viewer_palette
from .document_search import DocumentSearch
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)


def _presentation_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


def _build_ppt_css(dark: bool) -> str:
    """Build light- or dark-mode HTML stylesheet for presentation slide cards."""
    if dark:
        body_bg = "#18181b"
        body_text = "#e6edf3"
        card_bg = "#1e1e20"
        card_border = "#3a3a3c"
        accent = "#62a8ff"
        badge_bg = "#0a84ff"
        subtag_bg = "#25354a"
        title_col = "#f5f5f7"
        col_bg = "#252529"
        col_border = "#3a3a3c"
        heading_col = "#f5f5f7"
        subhead_col = "#a7a7ad"
        card_text = "#d1d5db"
        meta_bg = "#2c2c2e"
        meta_col = "#cbd5e1"
        tbl_border = "#3a3a3c"
        th_bg = "#2c2c2e"
        even_bg = "#242428"
        notes_bg = "#252529"
        notes_col = "#cbd5e1"
    else:
        body_bg = "#f1f3f5"
        body_text = "#24292e"
        card_bg = "#ffffff"
        card_border = "#d0d7de"
        accent = "#0969da"
        badge_bg = "#0969da"
        subtag_bg = "#eef2f8"
        title_col = "#1f2328"
        col_bg = "#f8fafc"
        col_border = "#e2e8f0"
        heading_col = "#1e293b"
        subhead_col = "#64748b"
        card_text = "#334155"
        meta_bg = "#f1f5f9"
        meta_col = "#475569"
        tbl_border = "#cbd5e1"
        th_bg = "#f1f5f9"
        even_bg = "#f8fafc"
        notes_bg = "#f8fafc"
        notes_col = "#475569"

    return f"""
<style>
body {{
    background-color: {body_bg};
    color: {body_text};
    padding: 24px;
    margin: 0;
}}
.slide-card {{
    background: {card_bg};
    color: {body_text};
    border: 1px solid {card_border};
    border-radius: 8px;
    padding: 28px 36px;
    margin: 0 auto 24px auto;
    box-shadow: 0 2px 6px rgba(0,0,0,0.06);
    max-width: 860px;
}}
.slide-stage-16x9 {{
    background: {card_bg};
    color: {body_text};
    border: 1px solid {card_border};
    border-radius: 10px;
    padding: 36px 48px;
    margin: 12px auto;
    max-width: 960px;
    min-height: 540px;
}}
.slide-chart, .slide-smartart {{
    background: {col_bg};
    border: 1px solid {col_border};
    border-radius: 6px;
    padding: 12px 16px;
    margin: 12px 0;
}}
.slide-chart-title, .slide-smartart-title {{
    font-weight: 600;
    color: {accent};
    margin-bottom: 8px;
}}
.slide-header {{
    border-bottom: 2px solid {accent};
    padding-bottom: 10px;
    margin-bottom: 18px;
}}
.slide-badge-row {{
    margin-bottom: 8px;
}}
.slide-badge {{
    display: inline-block;
    background-color: {badge_bg};
    color: #ffffff;
    font-size: {font_px('caption')}px;
    font-weight: 600;
    padding: 2px 10px;
    border-radius: 12px;
}}
.slide-subtag {{
    display: inline-block;
    background-color: {subtag_bg};
    color: {accent};
    font-size: {font_px('caption')}px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 4px;
    margin-left: 8px;
    letter-spacing: 0.5px;
}}
.slide-title {{
    font-size: 1.55em;
    font-weight: 700;
    color: {title_col};
    margin: 4px 0 0 0;
    line-height: 1.3;
}}
.slide-body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {body_text};
}}
.slide-col-card {{
    background: {col_bg};
    border: 1px solid {col_border};
    border-radius: 6px;
    padding: 12px 16px;
    margin: 10px 0;
}}
.slide-row-item {{
    margin: 8px 0;
}}
.card-num {{
    display: inline-block;
    font-size: 1.25em;
    font-weight: 700;
    color: {accent};
    margin-right: 6px;
}}
.card-heading {{
    font-size: 1.1em;
    font-weight: 600;
    color: {heading_col};
    margin: 4px 0;
}}
.card-subheading {{
    font-size: 0.9em;
    font-weight: 500;
    color: {subhead_col};
    margin: 2px 0 4px 0;
}}
.card-text {{
    font-size: 13.5px;
    color: {card_text};
    margin: 4px 0;
    line-height: 1.55;
}}
.slide-meta-row {{
    margin: 12px 0 4px 0;
}}
.slide-meta {{
    display: inline-block;
    background: {meta_bg};
    color: {meta_col};
    font-size: {font_px('footnote')}px;
    padding: 3px 10px;
    border-radius: 4px;
    margin-right: 8px;
    margin-bottom: 6px;
}}
.slide-table-container {{
    margin: 14px 0;
}}
.slide-table {{
    border-collapse: collapse;
    width: 100%;
}}
.slide-table th, .slide-table td {{
    border: 1px solid {tbl_border};
    padding: 8px 12px;
    text-align: left;
    font-size: {font_px('body')}px;
    color: {body_text};
}}
.slide-table th {{
    background-color: {th_bg};
    font-weight: 600;
    color: {heading_col};
}}
.slide-table tr:nth-child(even) td {{
    background-color: {even_bg};
}}
.slide-image-wrap {{
    text-align: center;
    margin: 14px 0;
}}
.slide-image-wrap img {{
    max-width: 100%;
    height: auto;
    border-radius: 6px;
    box-shadow: 0 1px 4px rgba(0,0,0,0.12);
}}
.slide-notes {{
    margin-top: 20px;
    padding: 12px 16px;
    background-color: {notes_bg};
    border-left: 4px solid {accent};
    border-radius: 0 6px 6px 0;
    font-size: {font_px('footnote')}px;
    color: {notes_col};
}}
.notes-title {{
    font-weight: 600;
    color: {heading_col};
    margin-bottom: 4px;
}}
ul {{
    padding-left: 24px;
    margin: 8px 0;
}}
li {{
    margin-bottom: 6px;
}}
</style>
"""


_PPT_CSS = _build_ppt_css(False)


def _find_best_title(slide: Any, slide_h: int) -> tuple[str, str]:
    """Identify the most prominent title and optional subtitle for a slide."""
    if slide.shapes.title and slide.shapes.title.has_text_frame and slide.shapes.title.text.strip():
        title = slide.shapes.title.text.strip()
        sub = ""
        for s in slide.shapes:
            if s != slide.shapes.title and s.has_text_frame:
                for p in s.text_frame.paragraphs:
                    t = p.text.strip()
                    if t and re.match(r"^(PART \d+|CONTENTS|第[一二三四五六七八九十]部分)$", t, re.I):
                        sub = t
                        break
                if sub:
                    break
        return title, sub

    candidates: list[tuple[float, float, float, str]] = []

    def scan(s: Any) -> None:
        if hasattr(s, "shapes"):
            for sub in s.shapes:
                scan(sub)
        elif s.has_text_frame:
            top = getattr(s, "top", 0) or 0
            for p in s.text_frame.paragraphs:
                txt = p.text.strip()
                if not txt:
                    continue
                # Filter out boilerplate / templates / urls / slogans
                if any(ign in txt for ign in [
                    "某某公司", "企业标志", "PPT模板", "http://", "https://",
                    "1ppt.com", "ibaotu.com", "泰/然/自/若",
                ]):
                    continue
                if txt in {"合作", "创新", "共赢"}:
                    continue
                if re.match(r"^(\d{1,2}|[IVXLCDM]+|[一二三四五六七八九十壹贰叁肆伍陆柒捌玖拾])$", txt):
                    continue

                max_sz = 0.0
                for r in p.runs:
                    if r.font and r.font.size:
                        max_sz = max(max_sz, r.font.size.pt)

                score = max_sz * 2.0
                if top < slide_h * 0.45:
                    score += 25.0
                if 2 <= len(txt) <= 30:
                    score += 20.0
                elif len(txt) > 60:
                    score -= 40.0

                candidates.append((score, max_sz, top, txt))

    for s in slide.shapes:
        scan(s)

    if not candidates:
        return tr("Untitled Slide"), ""

    candidates.sort(key=lambda c: -c[0])
    main_title = candidates[0][3]
    sub_title = ""

    for c in candidates[1:]:
        cand_txt = c[3]
        if cand_txt != main_title:
            if re.match(r"^(PART \d+|CONTENTS|第[一二三四五六七八九十]部分)$", cand_txt, re.I) or (
                len(cand_txt) <= 15 and c[2] < slide_h * 0.4
            ):
                sub_title = cand_txt
                break

    return main_title, sub_title


def _format_slide_content(slide: Any, main_title: str, sub_title: str, slide_w: int, slide_h: int) -> str:
    body_html: list[str] = []
    meta_items: list[str] = []

    shapes = list(slide.shapes)
    shapes.sort(key=lambda s: (getattr(s, "top", 0) or 0, getattr(s, "left", 0) or 0))

    has_body_groups = any(hasattr(s, "shapes") for s in shapes if (getattr(s, "top", 0) or 0) >= 1.5 * 914400)

    def extract_leaf_items(s: Any) -> list[tuple[str, Any]]:
        res: list[tuple[str, Any]] = []
        if hasattr(s, "shapes"):
            children = list(s.shapes)
            children.sort(key=lambda c: (getattr(c, "top", 0) or 0, getattr(c, "left", 0) or 0))
            for c in children:
                res.extend(extract_leaf_items(c))
        elif s.has_table:
            res.append(("table", s.table))
        elif hasattr(s, "image"):
            w = getattr(s, "width", 0) or 0
            h = getattr(s, "height", 0) or 0
            top = getattr(s, "top", 0) or 0
            left = getattr(s, "left", 0) or 0
            is_bg = (w >= slide_w * 0.9 and h >= slide_h * 0.9 and top == 0 and left == 0)
            if not is_bg:
                res.append(("image", s.image))
        elif s.has_text_frame:
            for p in s.text_frame.paragraphs:
                txt = p.text.strip()
                if txt:
                    max_sz = 0.0
                    for r in p.runs:
                        if r.font and r.font.size:
                            max_sz = max(max_sz, r.font.size.pt)
                    res.append(("text", txt, max_sz, p.level))
        return res

    def render_items(items: list[tuple[str, Any]], is_group: bool) -> str:
        card_parts = []
        for it in items:
            if it[0] == "text":
                t = it[1]
                sz = it[2]
                lvl = it[3]
                esc = html.escape(t)
                if re.match(r"^(\d{1,2}|[IVXLCDM]+|[一二三四五六七八九十壹贰叁肆伍陆柒捌玖拾])$", t):
                    card_parts.append(f'<span class="card-num">{esc}</span>')
                elif sz >= 20 or (len(t) <= 15 and any(k in t for k in ["标题", "回顾", "计划", "分析", "总结", "教训"])):
                    card_parts.append(f'<div class="card-heading">{esc.replace(chr(10), " ")}</div>')
                elif lvl > 0 or t.startswith(("•", "-", "*")):
                    clean_t = t.lstrip("•-* ").strip()
                    card_parts.append(f'<ul><li>{html.escape(clean_t)}</li></ul>')
                else:
                    card_parts.append(f'<p class="card-text">{esc.replace(chr(10), " ")}</p>')
            elif it[0] == "table":
                tbl = it[1]
                t_html = ['<div class="slide-table-container"><table class="slide-table">']
                for r_idx, row in enumerate(tbl.rows):
                    t_html.append('<tr>')
                    tag = 'th' if r_idx == 0 else 'td'
                    for cell in row.cells:
                        c_text = html.escape(cell.text.strip())
                        t_html.append(f'<{tag}>{c_text}</{tag}>')
                    t_html.append('</tr>')
                t_html.append('</table></div>')
                card_parts.append(''.join(t_html))
            elif it[0] == "image":
                try:
                    img = it[1]
                    blob = img.blob
                    if blob and len(blob) <= 20 * 1024 * 1024:
                        ct = getattr(img, "content_type", "image/png")
                        b64 = base64.b64encode(blob).decode("ascii")
                        card_parts.append(f'<div class="slide-image-wrap"><img src="data:{ct};base64,{b64}"/></div>')
                except Exception as exc:  # Slide renders without this image.
                    logger.debug("Failed to encode slide image: %s", exc)

        if card_parts:
            tag_cls = "slide-col-card" if is_group else "slide-row-item"
            return f'<div class="{tag_cls}">{" ".join(card_parts)}</div>'
        return ""

    if not has_body_groups:
        header_shapes = []
        body_shapes = []
        for s in shapes:
            if s == slide.shapes.title:
                continue
            top = getattr(s, "top", 0) or 0
            if top < 1.5 * 914400:
                header_shapes.append(s)
            else:
                body_shapes.append(s)

        for s in header_shapes:
            items = extract_leaf_items(s)
            filt = []
            for it in items:
                if it[0] == "text":
                    t = it[1]
                    if t == main_title or t == sub_title:
                        continue
                    if re.match(r"^(汇报[：:]|时间[：:]|演讲者[：:]|作者[：:]|日期[：:])", t):
                        meta_items.append(t)
                        continue
                    filt.append(it)
                else:
                    filt.append(it)
            res = render_items(filt, False)
            if res:
                body_html.append(res)

        # Cluster body shapes horizontally by center_x
        positioned_items = []
        for s in body_shapes:
            left = getattr(s, "left", 0) or 0
            top = getattr(s, "top", 0) or 0
            w = getattr(s, "width", 0) or 0
            center_x = (left + w / 2) / 914400
            items = extract_leaf_items(s)
            filt = []
            for it in items:
                if it[0] == "text":
                    t = it[1]
                    if t == main_title or t == sub_title:
                        continue
                    if re.match(r"^(汇报[：:]|时间[：:]|演讲者[：:]|作者[：:]|日期[：:])", t):
                        meta_items.append(t)
                        continue
                    filt.append(it)
                else:
                    filt.append(it)
            if filt:
                positioned_items.append((center_x, top / 914400, filt))

        positioned_items.sort(key=lambda x: x[0])
        clusters: list[dict[str, Any]] = []
        for item in positioned_items:
            placed = False
            for c in clusters:
                if abs(c["center_x"] - item[0]) < 1.2:
                    c["items"].extend(item[2])
                    c["center_x"] = (c["center_x"] + item[0]) / 2.0
                    placed = True
                    break
            if not placed:
                clusters.append({"center_x": item[0], "items": list(item[2])})
        clusters.sort(key=lambda c: c["center_x"])

        for c in clusters:
            res = render_items(c["items"], True)
            if res:
                body_html.append(res)
    else:
        for s in shapes:
            if s == slide.shapes.title:
                continue
            items = extract_leaf_items(s)
            filt = []
            for it in items:
                if it[0] == "text":
                    t = it[1]
                    if t == main_title or t == sub_title:
                        continue
                    if re.match(r"^(汇报[：:]|时间[：:]|演讲者[：:]|作者[：:]|日期[：:])", t):
                        meta_items.append(t)
                        continue
                    filt.append(it)
                else:
                    filt.append(it)
            res = render_items(filt, hasattr(s, "shapes"))
            if res:
                body_html.append(res)

    if meta_items:
        meta_html = "".join(f'<span class="slide-meta">{html.escape(m)}</span>' for m in meta_items)
        body_html.append(f'<div class="slide-meta-row">{meta_html}</div>')

    # Extract Charts & SmartArt referenced by this slide
    charts, smartart_groups = extract_pptx_charts_and_smartart(slide)
    for chart in charts:
        body_html.append(_render_chart_html(chart))
    for group in smartart_groups:
        body_html.append(_render_smartart_html(group))

    return "".join(body_html)


def _render_chart_html(chart: PptxChartData) -> str:
    """Render extracted PPTX chart labels and series into a clean HTML table block."""
    parts = ['<div class="slide-chart">']
    title = chart.title or tr("Chart")
    parts.append(f'<div class="slide-chart-title">{html.escape(title)}</div>')
    if chart.series:
        parts.append('<div class="slide-table-container"><table class="slide-table">')
        if chart.categories:
            parts.append("<tr><th></th>")
            for cat in chart.categories:
                parts.append(f"<th>{html.escape(cat)}</th>")
            parts.append("</tr>")
        for ser_name, vals in chart.series:
            parts.append(f"<tr><th>{html.escape(ser_name)}</th>")
            for v in vals:
                parts.append(f"<td>{html.escape(v)}</td>")
            parts.append("</tr>")
        parts.append("</table></div>")
    parts.append("</div>")
    return "".join(parts)


def _render_smartart_html(nodes: list[str]) -> str:
    """Render extracted PPTX SmartArt diagram nodes as a structured bulleted card."""
    items = "".join(f"<li>{html.escape(n)}</li>" for n in nodes)
    return (
        f'<div class="slide-smartart">'
        f'<div class="slide-smartart-title">{html.escape(tr("SmartArt"))}</div>'
        f"<ul>{items}</ul></div>"
    )


_PPT_TEXT_CHARS_ATOM = 0x0FA0  # UTF-16LE text
_PPT_TEXT_BYTES_ATOM = 0x0FA8  # 8-bit (Latin-1 low byte) text
_PPT_MAX_ATOM = 1024 * 1024


def extract_ppt_text_atoms(raw: bytes) -> list[str]:
    """Text of the TextCharsAtom / TextBytesAtom records in a binary .ppt stream.

    Each record header is 8 bytes: ver/instance (2), type (2), length (4), all
    little-endian.  Scanning for the two record types recovers slide text in
    reading order, including CJK text stored as UTF-16LE, which the printable
    byte scan used to garble.
    """
    import struct
    texts: list[str] = []
    markers = (struct.pack("<H", _PPT_TEXT_CHARS_ATOM), struct.pack("<H", _PPT_TEXT_BYTES_ATOM))
    end = len(raw) - 8
    pos = 0
    while pos <= end:
        # Jump to the next candidate record type instead of stepping byte by byte.
        hits = [h for h in (raw.find(m, pos + 2) for m in markers) if h != -1]
        if not hits:
            break
        pos = min(hits) - 2
        if pos > end:
            break
        rec_type = struct.unpack_from("<H", raw, pos + 2)[0]
        if rec_type in (_PPT_TEXT_CHARS_ATOM, _PPT_TEXT_BYTES_ATOM):
            ver = raw[pos] & 0x0F
            length = struct.unpack_from("<I", raw, pos + 4)[0]
            body_end = pos + 8 + length
            if ver == 0 and 0 < length <= _PPT_MAX_ATOM and body_end <= len(raw) and (
                rec_type == _PPT_TEXT_BYTES_ATOM or length % 2 == 0
            ):
                body = raw[pos + 8:body_end]
                codec = "utf-16-le" if rec_type == _PPT_TEXT_CHARS_ATOM else "latin-1"
                text = body.decode(codec, errors="replace").replace("\x0b", "\n").strip()
                if text and "\ufffd" not in text[:4]:
                    texts.append(text)
                pos = body_end
                continue
        pos += 1
    return texts


def _extract_printable_text(raw_bytes: bytes) -> str:
    pattern = re.compile(rb"[\x20-\x7e\n\r\t\x80-\xff]{4,}")
    matches = pattern.findall(raw_bytes)
    lines = []
    for m in matches:
        try:
            decoded = m.decode("utf-8")
        except UnicodeDecodeError:
            try:
                decoded = m.decode("gb18030")
            except UnicodeDecodeError:
                decoded = m.decode("latin1", errors="replace")
        s = decoded.strip()
        if s and len(s) > 2:
            lines.append(html.escape(s))
    return "<br/>".join(lines)


class PresentationPanel(BaseViewerPanel):
    """Viewer panel rendering PPTX, PPT, ODP, and Apple Keynote presentations."""

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.PRESENTATION]
    #: Bytes scanned for text records in a legacy .ppt.
    MAX_LEGACY_PPT_BYTES: int = 16 * 1024 * 1024
    SUPPORTED_EXTENSIONS = frozenset({
        ".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm", ".ppt", ".odp", ".key",
    })
    REQUIRED_PACKAGES = ["python-pptx"]

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._current_slide_idx: int = 1
        self._total_slides: int = 0
        self._slide_start_blocks: list[int] = []
        self._slide_cards: list[str] = []
        self._slide_titles: list[str] = []
        self._single_slide_mode: bool = False
        self._ql_generation: int = 0
        self._ql_cancel: Optional[threading.Event] = None
        self._ql_jobs: dict[int, QObject] = {}
        self._is_jumping: bool = False
        self._last_body_html: Optional[str] = None
        self._error_state: Optional[tuple[str, str]] = None

        self._jump_timer = QTimer(self)
        self._jump_timer.setSingleShot(True)
        self._jump_timer.timeout.connect(self._finish_jump)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 0. Compact toolbar: Outline sidebar | 16:9 Slide Mode | QuickLook | Counter
        self.toolbar_widget = QWidget(self)
        tb_layout = QHBoxLayout(self.toolbar_widget)
        tb_layout.setContentsMargins(*insets("sm", "xs"))
        tb_layout.setSpacing(space("xs"))

        self.outline_btn = QPushButton(tr("Slides"), self.toolbar_widget)
        self.outline_btn.setCheckable(True)
        self.outline_btn.setChecked(False)
        self.outline_btn.setToolTip(tr("Toggle Slide Outline Sidebar"))
        self.outline_btn.clicked.connect(self._toggle_outline_sidebar)
        tb_layout.addWidget(self.outline_btn)

        self.single_slide_btn = QPushButton(tr("Slide Mode (16:9)"), self.toolbar_widget)
        self.single_slide_btn.setCheckable(True)
        self.single_slide_btn.setChecked(False)
        self.single_slide_btn.setToolTip(tr("Toggle 16:9 Single-Slide Presentation Mode"))
        self.single_slide_btn.clicked.connect(self._on_single_slide_toggled)
        tb_layout.addWidget(self.single_slide_btn)

        self.quicklook_btn = QPushButton(tr("QuickLook"), self.toolbar_widget)
        self.quicklook_btn.setCheckable(True)
        self.quicklook_btn.setChecked(False)
        self.quicklook_btn.setToolTip(tr("Toggle macOS QuickLook High-Fidelity Preview"))
        self.quicklook_btn.clicked.connect(self._on_quicklook_toggled)
        self.quicklook_btn.hide()
        tb_layout.addWidget(self.quicklook_btn)

        tb_layout.addStretch()

        self.slide_counter_lbl = QLabel("", self.toolbar_widget)
        tb_layout.addWidget(self.slide_counter_lbl)

        layout.addWidget(self.toolbar_widget)

        # 1. Error / Notification banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ErrorBanner")
        banner_layout = QHBoxLayout(self.error_banner)
        banner_layout.setContentsMargins(*insets("md", "xs"))
        self.error_label = QLabel(self.error_banner)
        banner_layout.addWidget(self.error_label)
        banner_layout.addStretch()
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Central Splitter: Slide Outline Sidebar | Content Stack (Browser / QuickLook)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self.slide_outline_list = QListWidget(self.splitter)
        self.slide_outline_list.setObjectName("PresentationOutlineList")
        self.slide_outline_list.setMinimumWidth(140)
        self.slide_outline_list.setMaximumWidth(280)
        self.slide_outline_list.itemClicked.connect(self._on_outline_clicked)
        self.slide_outline_list.hide()

        self.content_stack = QStackedWidget(self.splitter)

        self.browser = QTextBrowser(self.content_stack)
        self.browser.installEventFilter(self)
        self.browser.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.content_stack.addWidget(self.browser)

        self.ql_preview = QuickLookPreviewWidget(self.content_stack)
        self.content_stack.addWidget(self.ql_preview)

        self.splitter.addWidget(self.slide_outline_list)
        self.splitter.addWidget(self.content_stack)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        layout.addWidget(self.splitter, stretch=1)

        # 3. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self._doc_search = DocumentSearch(self.search_bar, lambda: self.browser)
        self.search_bar.closed.connect(self._on_search_closed)
        layout.addWidget(self.search_bar)

        # 4. Bottom Footer / Navigation Toolbar
        self.footer_widget = CenteredFooterBar(self)
        self.footer_widget.setObjectName("PresentationFooter")

        self.pagination = PaginationCapsule(self.footer_widget, item_unit_name="Slide")
        self.prev_btn = self.pagination.prev_btn
        self.slide_spin = self.pagination.page_spin
        self.total_lbl = self.pagination.total_lbl
        self.next_btn = self.pagination.next_btn

        self.prev_btn.clicked.connect(self.go_prev_slide)
        self.next_btn.clicked.connect(self.go_next_slide)
        self.slide_spin.valueChanged.connect(self.jump_to_slide)
        self.footer_widget.center_layout.addWidget(self.pagination)

        self.info_lbl = QLabel(self.footer_widget)
        self.footer_widget.right_layout.addWidget(self.info_lbl)

        layout.addWidget(self.footer_widget)

        # Zoom shortcuts scoped to this panel so embedded QuickView does not conflict
        self._zoom_in = QShortcut(QKeySequence.StandardKey.ZoomIn, self)
        self._zoom_in.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._zoom_in.activated.connect(self.browser.zoomIn)
        self._zoom_out = QShortcut(QKeySequence.StandardKey.ZoomOut, self)
        self._zoom_out.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._zoom_out.activated.connect(self.browser.zoomOut)

        self._apply_theme()
        self.bind_theme(self._on_theme_changed)

    @property
    def is_loading(self) -> bool:
        return bool(self._ql_jobs)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        """Apply light/dark contrast stylesheets to widgets and slide cards."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _presentation_is_dark()
            pal = viewer_palette()
            # The slide view is document content and keeps the slide page colours.
            browser_qss = (
                "QTextBrowser { border: none; background-color: #18181b; color: #e6edf3; }"
                if dark
                else "QTextBrowser { border: none; background-color: #f1f3f5; color: #24292e; }"
            )
            styles = [
                (
                    self.error_banner,
                    f"QFrame#ErrorBanner {{ background-color: {pal.warn_bg}; "
                    f"border-bottom: 1px solid {pal.warn_border}; padding: 4px; }}",
                ),
                (self.error_label, f"color: {pal.warn_fg}; font-weight: 500; background: transparent;"),
                (
                    self.info_lbl,
                    f"color: {pal.secondary_fg}; font-size: {font_px('caption')}px; background: transparent;",
                ),
                (self.browser, browser_qss),
            ]

            for widget, style in styles:
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)

            if self._last_body_html is not None and getattr(self, "_rendered_dark", None) != dark:
                self._rendered_dark = dark
                sb = self.browser.verticalScrollBar()
                prev_scroll = sb.value()
                self._render_current_view(dark=dark)
                sb.setValue(prev_scroll)
        finally:
            self._updating_theme = False

    def _render_current_view(self, *, dark: Optional[bool] = None) -> None:
        """Render either all slides (continuous scroll) or the active 16:9 single slide."""
        is_dark = _presentation_is_dark() if dark is None else dark
        self._rendered_dark = is_dark
        css = _build_ppt_css(is_dark)

        if self._single_slide_mode and self._slide_cards:
            idx = max(1, min(self._current_slide_idx, len(self._slide_cards)))
            card_html = self._slide_cards[idx - 1].replace(
                'class="slide-card"', 'class="slide-stage-16x9"', 1
            )
            self.browser.setHtml(f"<html><head>{css}</head><body>{card_html}</body></html>")
            self._slide_start_blocks = [0] * self._total_slides
        elif self._last_body_html is not None:
            self.browser.setHtml(f"<html><head>{css}</head><body>{self._last_body_html}</body></html>")
            self._index_slide_anchors()

    def _toggle_outline_sidebar(self) -> None:
        self.slide_outline_list.setVisible(self.outline_btn.isChecked())

    def _populate_slide_outline(self, titles: list[str]) -> None:
        self._slide_titles = list(titles)
        self.slide_outline_list.clear()
        for idx, title in enumerate(self._slide_titles, start=1):
            item = QListWidgetItem(f"{idx}. {title}", self.slide_outline_list)
            item.setData(Qt.ItemDataRole.UserRole, idx)
            item.setToolTip(title)
            self.slide_outline_list.addItem(item)
        self.outline_btn.setEnabled(bool(self._slide_titles))
        if self._slide_titles:
            self.slide_outline_list.setCurrentRow(0)
        else:
            self.outline_btn.setChecked(False)
            self.slide_outline_list.hide()

    def _on_outline_clicked(self, item: QListWidgetItem) -> None:
        slide_num = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(slide_num, int):
            self.content_stack.setCurrentWidget(self.browser)
            self.jump_to_slide(slide_num)

    def _on_single_slide_toggled(self) -> None:
        self.set_single_slide_mode(self.single_slide_btn.isChecked())

    def set_single_slide_mode(self, enabled: bool) -> None:
        """Switch between continuous scroll and 16:9 single-slide presentation mode."""
        self._single_slide_mode = bool(enabled)
        self.single_slide_btn.blockSignals(True)
        self.single_slide_btn.setChecked(self._single_slide_mode)
        self.single_slide_btn.blockSignals(False)
        if self._slide_cards:
            self._render_current_view()
            if not self._single_slide_mode:
                self.browser.scrollToAnchor(f"slide_{self._current_slide_idx}")
        self._update_nav_buttons()

    def _on_quicklook_toggled(self) -> None:
        self.toggle_quicklook_preview(self.quicklook_btn.isChecked())

    def _cancel_quicklook_job(self) -> None:
        self._ql_generation += 1
        if self._ql_cancel is not None:
            self._ql_cancel.set()
            self._ql_cancel = None
        self._ql_jobs.clear()

    def toggle_quicklook_preview(self, enabled: bool) -> None:
        """Toggle between built-in slide cards and macOS QuickLook (qlmanage) high-fidelity view."""
        self._cancel_quicklook_job()
        gen = self._ql_generation
        self.quicklook_btn.blockSignals(True)
        self.quicklook_btn.setChecked(enabled)
        self.quicklook_btn.blockSignals(False)

        if not enabled:
            self.content_stack.setCurrentWidget(self.browser)
            return

        if not self.filepath or not is_qlmanage_available():
            self._show_error(tr("macOS QuickLook preview is not available in this environment."))
            self.quicklook_btn.blockSignals(True)
            self.quicklook_btn.setChecked(False)
            self.quicklook_btn.blockSignals(False)
            self.content_stack.setCurrentWidget(self.browser)
            return

        self.ql_preview.show_message(tr("Generating QuickLook preview…"))
        self.content_stack.setCurrentWidget(self.ql_preview)
        cancel_ev = threading.Event()
        self._ql_cancel = cancel_ev
        job = QlmanageRunnable(self.filepath, gen, cancel=cancel_ev)
        job.signals.finished.connect(
            self._on_qlmanage_finished, Qt.ConnectionType.QueuedConnection
        )
        self._ql_jobs[gen] = job.signals
        QThreadPool.globalInstance().start(job)

    def _on_qlmanage_finished(
        self,
        generation: int,
        filepath: str,
        preview_path: object,
        temp_dir: object,
        error: object,
    ) -> None:
        self._ql_jobs.pop(generation, None)
        td = temp_dir if isinstance(temp_dir, str) else None
        if generation != self._ql_generation or filepath != self.filepath:
            cleanup_temp_dir(td)
            return
        if isinstance(preview_path, str) and os.path.isfile(preview_path):
            kind = "pdf" if preview_path.lower().endswith(".pdf") else "image"
            if self.ql_preview.show_preview(preview_path, kind=kind, temp_dir=td):
                self.content_stack.setCurrentWidget(self.ql_preview)
                return
        cleanup_temp_dir(td)
        err_msg = str(error) if error else tr("QuickLook preview failed.")
        self._show_error(safe_tr("QuickLook fallback to built-in view: %s", err_msg))
        self.quicklook_btn.blockSignals(True)
        self.quicklook_btn.setChecked(False)
        self.quicklook_btn.blockSignals(False)
        self.content_stack.setCurrentWidget(self.browser)

    def _index_slide_anchors(self) -> None:
        """Record each slide's first block from its private ``__slide_N`` anchor.

        Searching for the translated "Slide n / m" badge broke after a language
        or theme change and could match body text; anchors are stable.
        """
        found: dict[int, int] = {}
        block = self.browser.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    for name in frag.charFormat().anchorNames():
                        if name.startswith("__slide_"):
                            try:
                                found.setdefault(int(name[8:]), block.blockNumber())
                            except ValueError:
                                pass
                it += 1
            block = block.next()
        self._slide_start_blocks = []
        for idx in range(1, max(self._total_slides, len(found)) + 1):
            previous = self._slide_start_blocks[-1] if self._slide_start_blocks else 0
            self._slide_start_blocks.append(found.get(idx, previous))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched == self.browser and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_PageDown or (
                self._single_slide_mode and key in (Qt.Key.Key_Right, Qt.Key.Key_Space)
            ):
                if self._total_slides > 1 and self._current_slide_idx < self._total_slides:
                    self.go_next_slide()
                    return True
            elif key == Qt.Key.Key_PageUp or (
                self._single_slide_mode and key == Qt.Key.Key_Left
            ):
                if self._total_slides > 1 and self._current_slide_idx > 1:
                    self.go_prev_slide()
                    return True
        return super().eventFilter(watched, event)

    def go_next_slide(self) -> None:
        """Navigate smoothly to the next slide."""
        if self._total_slides > 0 and self._current_slide_idx < self._total_slides:
            self.jump_to_slide(self._current_slide_idx + 1)

    def go_prev_slide(self) -> None:
        """Navigate smoothly to the previous slide."""
        if self._total_slides > 0 and self._current_slide_idx > 1:
            self.jump_to_slide(self._current_slide_idx - 1)

    def jump_to_slide(self, slide_num: int) -> None:
        """Jump to specified 1-based slide number."""
        if self._total_slides <= 0:
            return
        slide_num = max(1, min(slide_num, self._total_slides))
        self._current_slide_idx = slide_num
        self._is_jumping = True

        self.slide_spin.blockSignals(True)
        self.slide_spin.setValue(slide_num)
        self.slide_spin.blockSignals(False)
        if 0 <= slide_num - 1 < self.slide_outline_list.count():
            self.slide_outline_list.blockSignals(True)
            self.slide_outline_list.setCurrentRow(slide_num - 1)
            self.slide_outline_list.blockSignals(False)
        self._update_nav_buttons()

        if self._single_slide_mode and self._slide_cards:
            self._render_current_view()
        else:
            self.browser.scrollToAnchor(f"slide_{slide_num}")
        self._jump_timer.start(150)

    def _finish_jump(self) -> None:
        self._is_jumping = False

    def _update_nav_buttons(self) -> None:
        has_slides = self._total_slides > 1
        self.prev_btn.setEnabled(has_slides and self._current_slide_idx > 1)
        self.next_btn.setEnabled(has_slides and self._current_slide_idx < self._total_slides)
        if hasattr(self, "slide_counter_lbl"):
            if self._total_slides > 0:
                self.slide_counter_lbl.setText(
                    safe_tr("Slide %d / %d", self._current_slide_idx, self._total_slides)
                )
            else:
                self.slide_counter_lbl.setText("")
        self.footer_widget.do_layout()

    def _on_scroll(self, value: int) -> None:
        if self._single_slide_mode or self._is_jumping or not self._slide_start_blocks or self._total_slides <= 1:
            return

        scrollbar = self.browser.verticalScrollBar()
        if scrollbar.value() <= 5:
            idx = 1
        elif scrollbar.maximum() > 0 and scrollbar.value() >= scrollbar.maximum() - 5:
            idx = self._total_slides
        else:
            top_cursor = self.browser.cursorForPosition(QPoint(20, 20))
            top_block = top_cursor.blockNumber()
            idx = bisect.bisect_right(self._slide_start_blocks, top_block)
            idx = max(1, min(idx, self._total_slides))

        if idx != self._current_slide_idx:
            self._current_slide_idx = idx
            self.slide_spin.blockSignals(True)
            self.slide_spin.setValue(idx)
            self.slide_spin.blockSignals(False)
            if 0 <= idx - 1 < self.slide_outline_list.count():
                self.slide_outline_list.blockSignals(True)
                self.slide_outline_list.setCurrentRow(idx - 1)
                self.slide_outline_list.blockSignals(False)
            self._update_nav_buttons()

    def show_search_bar(self) -> None:
        """Display search bar for finding text in slides."""
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Search *text* in the rendered content (counted, highlighted, wrapping)."""
        self._doc_search.search(text, forward)

    def load(self, filepath: str) -> None:
        """Load and display presentation content (PPTX, PPT, ODP, or Apple Keynote)."""
        self._jump_timer.stop()
        self._cancel_quicklook_job()
        self._ql_jobs.clear()
        self.ql_preview.clear_preview()
        self.content_stack.setCurrentWidget(self.browser)
        self.quicklook_btn.blockSignals(True)
        self.quicklook_btn.setChecked(False)
        self.quicklook_btn.blockSignals(False)

        self.filepath = filepath
        self._is_loaded = True
        self._current_slide_idx = 1
        self._total_slides = 0
        self._slide_start_blocks.clear()
        self._slide_cards = []
        self._populate_slide_outline([])
        self._is_jumping = False
        self._last_body_html = None
        self._error_state = None
        self.error_banner.hide()
        self.browser.clear()

        ext = os.path.splitext(filepath)[1].lower()
        self.quicklook_btn.setVisible(ext == ".pptx" and feature_available("quicklook") and is_qlmanage_available())

        if ext == ".key":
            self._load_keynote(filepath)
            return

        try:
            st = os.stat(filepath)
        except OSError:
            self._error_state = ("empty", "")
            self._show_error(tr("Presentation is empty."))
            self._update_footer_state(0)
            return

        if not stat.S_ISREG(st.st_mode):
            self._error_state = ("special", filepath)
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            self._update_footer_state(0)
            return

        if st.st_size == 0:
            self._error_state = ("empty", "")
            self._show_error(tr("Presentation is empty."))
            self._update_footer_state(0)
            return

        if st.st_size > self.MAX_RENDER_SIZE:
            size_detail = (
                f"{tr('Large File')} ({st.st_size / (1024 * 1024):.1f} {tr('MB')} "
                f"> {self.MAX_RENDER_SIZE / (1024 * 1024):.1f} {tr('MB')})"
            )
            self._error_state = ("load_error", size_detail)
            self._show_error(safe_tr("Error loading presentation: %s", size_detail))
            self._update_footer_state(0)
            return

        if ext == ".pptx":
            self._load_pptx(filepath)
        elif ext == ".ppt":
            self._load_ppt(filepath)
        elif ext == ".odp":
            self._load_odp(filepath)
        else:
            self._load_pptx(filepath)

    def _load_keynote(self, filepath: str) -> None:
        """Load an Apple Keynote (.key) ZIP archive or macOS package bundle via QuickLook preview."""
        if not os.path.exists(filepath):
            self._error_state = ("empty", "")
            self._show_error(tr("Presentation is empty."))
            self._update_footer_state(0)
            return
        if not os.path.isdir(filepath):
            try:
                st = os.stat(filepath)
                if not stat.S_ISREG(st.st_mode):
                    self._error_state = ("special", filepath)
                    self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                    self._update_footer_state(0)
                    return
            except OSError:
                self._error_state = ("empty", "")
                self._show_error(tr("Presentation is empty."))
                self._update_footer_state(0)
                return

        result = extract_iwork_preview(filepath)
        if result is None:
            self._show_error(missing_iwork_preview_message(tr("No embedded QuickLook preview found in this Keynote presentation.")))
            self._update_footer_state(0)
            return

        ok = self.ql_preview.show_preview(
            result.preview_path, kind=result.kind, temp_dir=result.temp_dir
        )
        if ok:
            self.content_stack.setCurrentWidget(self.ql_preview)
            self.info_lbl.setText(tr("Apple Keynote preview"))
        else:
            cleanup_temp_dir(result.temp_dir)
            self._show_error(tr("Unable to display embedded Keynote preview."))
            self._update_footer_state(0)

    def _load_odp(self, filepath: str) -> None:
        """Parse an OpenDocument Presentation (.odp) using zero-dependency XML extraction."""
        try:
            odp_slides = parse_odp_slides(filepath)
            total = len(odp_slides)
            if total == 0:
                self._error_state = ("no_slides", "")
                self._show_error(tr("Presentation contains no slides."))
                self._update_footer_state(0)
                return

            cards_html: list[str] = []
            titles: list[str] = []
            for idx, slide in enumerate(odp_slides, start=1):
                titles.append(slide.title or safe_tr("Slide %d", idx))
                body_parts: list[str] = []
                for p in slide.body_paragraphs:
                    body_parts.append(f'<p class="card-text">{html.escape(p)}</p>')
                for tbl in slide.tables:
                    t_html = ['<div class="slide-table-container"><table class="slide-table">']
                    for r_idx, row in enumerate(tbl):
                        tag = "th" if r_idx == 0 else "td"
                        t_html.append(
                            "<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in row) + "</tr>"
                        )
                    t_html.append("</table></div>")
                    body_parts.append("".join(t_html))
                for mime, b64 in slide.images:
                    body_parts.append(
                        f'<div class="slide-image-wrap"><img src="data:{html.escape(mime)};base64,{b64}"/></div>'
                    )

                badge_text = safe_tr("Slide %d / %d", idx, total)
                card = [
                    '<div class="slide-card">',
                    f'<a name="slide_{idx}"></a><a name="__slide_{idx}"></a>',
                    '<div class="slide-header">',
                    f'<div class="slide-badge-row"><span class="slide-badge">{badge_text}</span></div>',
                    f'<div class="slide-title">{html.escape(slide.title)}</div>',
                    '</div>',
                    '<div class="slide-body">',
                    "".join(body_parts) if body_parts else f'<p><i>{tr("(No text content)")}</i></p>',
                    '</div>',
                ]
                if slide.notes:
                    card.append(
                        f'<div class="slide-notes"><div class="notes-title">{tr("Presenter Notes:")}</div>'
                        f'<p>{html.escape(slide.notes)}</p></div>'
                    )
                card.append("</div>")
                cards_html.append("".join(card))

            self._slide_cards = cards_html
            self._last_body_html = "".join(cards_html)
            self._total_slides = total
            self._populate_slide_outline(titles)
            self._render_current_view()
            self._update_footer_state(total)
        except (zipfile.BadZipFile, Exception) as exc:
            self._error_state = ("load_error", str(exc))
            self._show_error(safe_tr("Error loading presentation: %s", str(exc)))
            self.browser.setPlainText(tr("Unable to display presentation."))
            self._update_footer_state(0)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _update_footer_state(self, total: int) -> None:
        self._total_slides = max(1, total) if total > 0 else 0
        self._current_slide_idx = 1
        self.slide_spin.blockSignals(True)
        self.slide_spin.setMinimum(1)
        self.slide_spin.setMaximum(max(1, total))
        self.slide_spin.setValue(1)
        self.slide_spin.blockSignals(False)
        self.total_lbl.setText(f"/ {max(1, total)}")
        if total > 0:
            self.info_lbl.setText(safe_tr("%d slides", total))
        else:
            self.info_lbl.setText("")
        self._update_nav_buttons()

    def _load_pptx(self, filepath: str) -> None:
        try:
            st = os.stat(filepath)
            if not stat.S_ISREG(st.st_mode):
                self._error_state = ("special", filepath)
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                self._update_footer_state(0)
                return

            prs = open_presentation(filepath)
            slides = list(prs.slides)
            total = len(slides)

            if total == 0:
                self._error_state = ("no_slides", "")
                self._show_error(tr("Presentation contains no slides."))
                self._update_footer_state(0)
                return

            slide_w = prs.slide_width
            slide_h = prs.slide_height

            cards_html = []
            titles: list[str] = []
            for idx, slide in enumerate(slides, start=1):
                title_text, sub_title = _find_best_title(slide, slide_h)
                titles.append(title_text)
                body_content = _format_slide_content(slide, title_text, sub_title, slide_w, slide_h)
                notes_text = ""

                # Extract presenter notes
                try:
                    if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                        notes_text = slide.notes_slide.notes_text_frame.text.strip()
                except Exception as exc:  # Slide renders without notes.
                    logger.debug("Failed to extract slide notes: %s", exc)

                # Build slide card HTML
                badge_text = safe_tr("Slide %d / %d", idx, total)
                card = ['<div class="slide-card">']
                card.append(f'<a name="slide_{idx}"></a><a name="__slide_{idx}"></a>')
                card.append('<div class="slide-header">')
                card.append('<div class="slide-badge-row">')
                card.append(f'<span class="slide-badge">{badge_text}</span>')
                if sub_title:
                    card.append(f'<span class="slide-subtag">{html.escape(sub_title)}</span>')
                card.append('</div>')
                card.append(f'<div class="slide-title">{html.escape(title_text)}</div>')
                card.append('</div>')

                card.append('<div class="slide-body">')
                if body_content:
                    card.append(body_content)
                else:
                    card.append(f'<p><i>{tr("(No text content)")}</i></p>')
                card.append('</div>')

                if notes_text:
                    card.append('<div class="slide-notes">')
                    card.append(f'<div class="notes-title">{tr("Presenter Notes:")}</div>')
                    card.append(f'<p>{html.escape(notes_text)}</p>')
                    card.append('</div>')

                card.append('</div>')
                cards_html.append(''.join(card))

            self._slide_cards = cards_html
            self._last_body_html = ''.join(cards_html)
            self._total_slides = total
            self._populate_slide_outline(titles)
            self._render_current_view()

            self._update_footer_state(total)

        except (zipfile.BadZipFile, Exception) as e:
            self._error_state = ("pptx_error", str(e))
            self._show_error(safe_tr("Could not read PPTX presentation: %s", str(e)))
            self.browser.setPlainText(tr("Unable to display presentation."))
            self._update_footer_state(0)

    def _load_ppt(self, filepath: str) -> None:
        try:
            st = os.stat(filepath)
            if not stat.S_ISREG(st.st_mode):
                self._error_state = ("special", filepath)
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                self._update_footer_state(0)
                return

            with open(filepath, "rb") as f:
                raw = f.read(self.MAX_LEGACY_PPT_BYTES)
            texts = extract_ppt_text_atoms(raw)
            if texts:
                extracted = "<br/>".join(html.escape(t).replace("\r", "<br/>").replace("\n", "<br/>") for t in texts)
            else:
                extracted = _extract_printable_text(raw)
            self._error_state = ("legacy_ppt", "")
            self._show_error(
                tr("Showing extracted text preview for legacy format (.ppt).")
            )
            card = (
                f'<div class="slide-card"><div class="slide-header">'
                f'<div class="slide-title">{tr("Extracted Presentation Text")}</div></div>'
                f'<div class="slide-body"><p>{extracted}</p></div></div>'
            )
            self._last_body_html = card
            dark = _presentation_is_dark()
            self._rendered_dark = dark
            css = _build_ppt_css(dark)
            full_html = f"<html><head>{css}</head><body>{card}</body></html>"
            self.browser.setHtml(full_html)
            self._update_footer_state(1)
        except Exception as e:
            self._error_state = ("load_error", str(e))
            self._show_error(safe_tr("Error loading presentation: %s", str(e)))
            self.browser.setPlainText("")
            self._update_footer_state(0)

    def cleanup(self) -> None:
        super().cleanup()
        self._jump_timer.stop()
        self._cancel_quicklook_job()
        self._ql_jobs.clear()
        if hasattr(self, "ql_preview"):
            self.ql_preview.cleanup()
        if hasattr(self, "content_stack"):
            self.content_stack.setCurrentWidget(self.browser)
        self._current_slide_idx = 1
        self._total_slides = 0
        self._slide_start_blocks.clear()
        self._slide_cards = []
        if hasattr(self, "slide_outline_list"):
            self._populate_slide_outline([])
        self._is_jumping = False
        self._last_body_html = None
        self._error_state = None
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.browser.clear()
        self.slide_spin.blockSignals(True)
        self.slide_spin.setValue(1)
        self.slide_spin.setMaximum(1)
        self.slide_spin.blockSignals(False)
        self.total_lbl.setText("/ 1")
        self.info_lbl.setText("")
        self._update_nav_buttons()

    def retranslate_ui(self) -> None:
        if hasattr(self, "outline_btn"):
            self.outline_btn.setText(tr("Slides"))
            self.outline_btn.setToolTip(tr("Toggle Slide Outline Sidebar"))
        if hasattr(self, "single_slide_btn"):
            self.single_slide_btn.setText(tr("Slide Mode (16:9)"))
            self.single_slide_btn.setToolTip(tr("Toggle 16:9 Single-Slide Presentation Mode"))
        if hasattr(self, "quicklook_btn"):
            self.quicklook_btn.setText(tr("QuickLook"))
            self.quicklook_btn.setToolTip(tr("Toggle macOS QuickLook High-Fidelity Preview"))
        if hasattr(self, "pagination"):
            self.pagination.update_tooltips()
        else:
            self.prev_btn.setToolTip(tr("Previous Slide"))
            self.next_btn.setToolTip(tr("Next Slide"))
            self.slide_spin.setToolTip(tr("Slide Number"))
        if hasattr(self, "search_bar"):
            self.search_bar.retranslate_ui()
        if self._total_slides > 0:
            self.info_lbl.setText(safe_tr("%d slides", self._total_slides))
        else:
            self.info_lbl.setText("")
        self._update_nav_buttons()
        if self._error_state is not None:
            kind, detail = self._error_state
            if kind == "empty":
                self._show_error(tr("Presentation is empty."))
            elif kind == "special":
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", detail))
            elif kind == "no_slides":
                self._show_error(tr("Presentation contains no slides."))
            elif kind == "legacy_ppt":
                self._show_error(tr("Showing extracted text preview for legacy format (.ppt)."))
            elif kind == "pptx_error":
                self._show_error(safe_tr("Could not read PPTX presentation: %s", detail))
            elif kind == "load_error":
                self._show_error(safe_tr("Error loading presentation: %s", detail))

