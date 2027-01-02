"""Helper utilities, async parser, ANSI/Pygments renderers, SVG rasterizer, and exporters for NotebookPanel."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from functools import lru_cache
import html
import json
import logging
import re
from typing import Any, Callable, Optional
import urllib.parse

from PySide6.QtCore import QByteArray, QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from atbcmder.core.theme_metrics import font_px
from atbcmder.core.i18n import safe_tr
from .html_sanitizer import safe_data_image_uri, sanitize_html
from .latex_text import latex_to_html
from .markdown_blocks import callout_css, caption_diagrams, render_callouts
from .markdown_engine import can_use_fast_engine, convert_markdown, convert_with_fallback
from .markdown_renderer import preprocess_gfm
from .notebook_folding import NotebookFolding

_log = logging.getLogger(__name__)

_ANSI_SEQ_RE = re.compile(r"\x1b\[([0-9;]*)([a-zA-Z])")
_HEADING_TAG_RE = re.compile(r"(<h([1-6])(?:\s[^>]*)?>)(.*?)(</h\2>)", re.IGNORECASE | re.DOTALL)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_ATTACHMENT_IMG_RE = re.compile(
    r"""(<img\b[^>]*?\bsrc\s*=\s*)(["'])attachment:([^"']+)\2""",
    re.IGNORECASE,
)

_MATH_DELIMITERS_RE = re.compile(r"^\s*(?:\$\$?|\\\[|\\\()\s*|\s*(?:\$\$?|\\\]|\\\))\s*$")
#: Output types and script contents that only work with a running JavaScript library.
_INTERACTIVE_MIMES = (
    ("application/vnd.plotly", "Plotly"),
    ("application/vnd.jupyter.widget", "ipywidgets"),
    ("application/vnd.bokehjs", "Bokeh"),
    ("application/vnd.holoviews", "HoloViews"),
    ("application/vnd.vega", "Vega"),
    ("application/javascript", "JavaScript"),
)
_INTERACTIVE_SCRIPTS = (
    ("plotly", "Plotly"), ("bokeh", "Bokeh"), ("vega", "Vega"), ("leaflet", "Leaflet"), ("widget", "ipywidgets"),
)

# Light- and dark-mode ANSI 16-color palettes tuned for crisp contrast.
_ANSI_FG_LIGHT: dict[int, str] = {
    30: "#24292e", 31: "#cf222e", 32: "#1a7f37", 33: "#9a6700",
    34: "#0969da", 35: "#8250df", 36: "#1b7c83", 37: "#57606a",
    90: "#6e7781", 91: "#a40e26", 92: "#2da44e", 93: "#bf8700",
    94: "#218bff", 95: "#a475f9", 96: "#3192aa", 97: "#24292e",
}
_ANSI_FG_DARK: dict[int, str] = {
    30: "#6e7681", 31: "#ff7b72", 32: "#3fb950", 33: "#d29922",
    34: "#58a6ff", 35: "#bc8cff", 36: "#39c5cf", 37: "#c9d1d9",
    90: "#8b949e", 91: "#ffa198", 92: "#56d364", 93: "#e3b341",
    94: "#79c0ff", 95: "#d2a8ff", 96: "#56d4dd", 97: "#f0f6fc",
}
_ANSI_BG_LIGHT: dict[int, str] = {
    40: "#eaeef2", 41: "#ffebe9", 42: "#dafbe1", 43: "#fff8c5",
    44: "#ddf4ff", 45: "#fbefff", 46: "#ddf4ff", 47: "#f6f8fa",
    100: "#d0d7de", 101: "#ffcecb", 102: "#aceebb", 103: "#fae17d",
    104: "#b6e3ff", 105: "#ecd8ff", 106: "#b6e3ff", 107: "#ffffff",
}
_ANSI_BG_DARK: dict[int, str] = {
    40: "#21262d", 41: "#490202", 42: "#04260f", 43: "#3b2300",
    44: "#0c2d6b", 45: "#2e1a47", 46: "#0d3540", 47: "#30363d",
    100: "#30363d", 101: "#67060c", 102: "#0f5323", 103: "#5a3800",
    104: "#1158c7", 105: "#4c2889", 106: "#1b4b5a", 107: "#484f58",
}


@dataclass(frozen=True)
class NotebookOutlineEntry:
    """Single item in the NotebookPanel cell & heading outline sidebar."""

    kind: str  # "heading" | "code"
    title: str
    anchor: str
    level: int
    cell_index: int


@dataclass
class NotebookCellData:
    """Normalized representation of a single Jupyter notebook cell."""

    index: int
    cell_type: str
    source: str
    execution_count: Optional[int] = None
    outputs: list[dict[str, Any]] = field(default_factory=list)
    attachments: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Name given in a ``# %% Title`` marker.
    title: str = ""


@dataclass
class ParsedNotebook:
    """Structured result of parsing a notebook or a script with ``# %%`` cells."""

    kernel_name: str
    language: str
    cells: list[NotebookCellData] = field(default_factory=list)
    code_count: int = 0
    markdown_count: int = 0


@dataclass
class RenderedNotebook:
    """Sanitized HTML body plus outline entries and binary resources to register on QTextDocument."""

    #: One card for each cell, in order; empty when nothing of the cell is shown.
    cards: list[str] = field(default_factory=list)
    outline: list[NotebookOutlineEntry] = field(default_factory=list)
    svg_resources: list[tuple[str, bytes]] = field(default_factory=list)
    image_resources: list[tuple[str, bytes]] = field(default_factory=list)

    @property
    def cards_html(self) -> str:
        return "".join(self.cards)


def clean_source(source: Any) -> str:
    """Normalize notebook cell source (list of lines or single string)."""
    if isinstance(source, list):
        return "".join(str(item) for item in source if item is not None)
    return str(source) if source is not None else ""


def _ansi_256_to_hex(n: int) -> str:
    """Convert a 256-color ANSI index (0-255) to a CSS hex color."""
    n = max(0, min(255, int(n)))
    if n < 16:
        base16 = [
            "#000000", "#800000", "#008000", "#808000", "#000080", "#800080", "#008080", "#c0c0c0",
            "#808080", "#ff0000", "#00ff00", "#ffff00", "#0000ff", "#ff00ff", "#00ffff", "#ffffff",
        ]
        return base16[n]
    if n < 232:
        idx = n - 16
        r = (idx // 36) % 6
        g = (idx // 6) % 6
        b = idx % 6
        levels = [0, 95, 135, 175, 215, 255]
        return f"#{levels[r]:02x}{levels[g]:02x}{levels[b]:02x}"
    gray = 8 + (n - 232) * 10
    return f"#{gray:02x}{gray:02x}{gray:02x}"


def ansi_to_html(text: str, *, dark: bool = False) -> str:
    """Convert ANSI SGR escape sequences into safe inline ``<span style="...">`` HTML."""
    if not text:
        return ""
    if "\x1b[" not in text:
        return html.escape(text)

    fg_map = _ANSI_FG_DARK if dark else _ANSI_FG_LIGHT
    bg_map = _ANSI_BG_DARK if dark else _ANSI_BG_LIGHT

    fg: Optional[str] = None
    bg: Optional[str] = None
    bold = False
    dim = False
    italic = False
    underline = False

    out: list[str] = []
    pos = 0

    def _emit_segment(segment: str) -> None:
        if not segment:
            return
        escaped = html.escape(segment)
        styles: list[str] = []
        if fg:
            styles.append(f"color: {fg}")
        if bg:
            styles.append(f"background-color: {bg}")
        if bold:
            styles.append("font-weight: 700")
        elif dim:
            styles.append("color: #8b949e" if dark else "color: #6e7781")
        if italic:
            styles.append("font-style: italic")
        if underline:
            styles.append("text-decoration: underline")
        if styles:
            out.append(f'<span style="{"; ".join(styles)}">{escaped}</span>')
        else:
            out.append(escaped)

    for match in _ANSI_SEQ_RE.finditer(text):
        _emit_segment(text[pos:match.start()])
        pos = match.end()
        if match.group(2) != "m":
            continue  # Non-SGR control sequence: strip safely.
        raw_params = match.group(1)
        codes = [int(p) for p in raw_params.split(";") if p.isdecimal()] if raw_params else [0]
        i = 0
        while i < len(codes):
            code = codes[i]
            if code == 0:
                fg = bg = None
                bold = dim = italic = underline = False
            elif code == 1:
                bold = True
            elif code == 2:
                dim = True
            elif code == 3:
                italic = True
            elif code == 4:
                underline = True
            elif code == 22:
                bold = False
                dim = False
            elif code == 23:
                italic = False
            elif code == 24:
                underline = False
            elif code == 39:
                fg = None
            elif code == 49:
                bg = None
            elif code in fg_map:
                fg = fg_map[code]
            elif code in bg_map:
                bg = bg_map[code]
            elif code in (38, 48) and i + 1 < len(codes):
                is_fg = code == 38
                mode = codes[i + 1]
                if mode == 5 and i + 2 < len(codes):
                    color = _ansi_256_to_hex(codes[i + 2])
                    if is_fg:
                        fg = color
                    else:
                        bg = color
                    i += 2
                elif mode == 2 and i + 4 < len(codes):
                    r = max(0, min(255, codes[i + 2]))
                    g = max(0, min(255, codes[i + 3]))
                    b = max(0, min(255, codes[i + 4]))
                    color = f"#{r:02x}{g:02x}{b:02x}"
                    if is_fg:
                        fg = color
                    else:
                        bg = color
                    i += 4
            i += 1

    _emit_segment(text[pos:])
    return "".join(out)


@lru_cache(maxsize=2)
def get_pygments_css(dark: bool) -> str:
    """Return full Pygments ``HtmlFormatter`` stylesheet definitions for light or dark mode."""
    try:
        from pygments.formatters import HtmlFormatter
        from pygments.styles import get_all_styles

        available = set(get_all_styles())
        if dark:
            style_name = "github-dark" if "github-dark" in available else "monokai"
        else:
            style_name = "default"
        formatter = HtmlFormatter(style=style_name)
        raw_css = formatter.get_style_defs(".highlight")
        # Strip any external url(...) references defensively.
        return re.sub(r"url\s*\([^)]*\)", "", raw_css, flags=re.IGNORECASE)
    except Exception as exc:
        _log.debug("Pygments CSS generation fallback: %s", exc)
        if dark:
            return (
                ".highlight .k { color: #ff7b72; font-weight: 600; }\n"
                ".highlight .nf { color: #d2a8ff; font-weight: 600; }\n"
                ".highlight .s, .highlight .s2, .highlight .s1 { color: #a5d6ff; }\n"
                ".highlight .mi, .highlight .mf { color: #79c0ff; }\n"
                ".highlight .c, .highlight .c1 { color: #8b949e; font-style: italic; }\n"
                ".highlight .o { color: #ff7b72; }\n"
                ".highlight .nb { color: #ffa657; }\n"
            )
        return (
            ".highlight .k { color: #cf222e; font-weight: 600; }\n"
            ".highlight .nf { color: #8250df; font-weight: 600; }\n"
            ".highlight .s, .highlight .s2, .highlight .s1 { color: #0a3069; }\n"
            ".highlight .mi, .highlight .mf { color: #0550ae; }\n"
            ".highlight .c, .highlight .c1 { color: #6e7781; font-style: italic; }\n"
            ".highlight .o { color: #cf222e; }\n"
            ".highlight .nb { color: #953800; }\n"
        )


def build_notebook_css(dark: bool, *, cards: bool = True) -> str:
    """Style sheet of a notebook page.

    *cards* gives the cells a background of their own, for web browsers.  Qt would
    paint it behind each line instead of behind the whole cell.
    """
    if dark:
        body_text = "#e6edf3"
        body_bg = "#18181b"
        card_bg = "#1e1e20"
        border = "#3a3a3c"
        inner_border = "#30323a"
        prompt_in = "#62a8ff"
        prompt_out = "#ff8a80"
        code_bg = "#252529"
        stream_bg = "#222226"
        stderr_bg = "#332418"
        stderr_border = "#f59e0b"
        stderr_text = "#fcd34d"
        err_bg = "#3d1b1e"
        err_text = "#ff8a80"
        img_bg = "#ffffff"
        th_bg = "#2c2c2e"
        even_bg = "#242428"
        quote_text = "#a7a7ad"
    else:
        body_text = "#24292e"
        body_bg = "#f6f8fa"
        card_bg = "#ffffff"
        border = "#d0d7de"
        inner_border = "#e1e4e8"
        prompt_in = "#0969da"
        prompt_out = "#cf222e"
        code_bg = "#f6f8fa"
        stream_bg = "#ffffff"
        stderr_bg = "#fff5eb"
        stderr_border = "#d97706"
        stderr_text = "#9a3412"
        err_bg = "#fff8f7"
        err_text = "#cf222e"
        img_bg = "transparent"
        th_bg = "#f6f8fa"
        even_bg = "#fcfcfc"
        quote_text = "#57606a"

    pygments_css = get_pygments_css(dark)

    return f"""
<style>
body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {body_text};
    background-color: {body_bg};
    padding: 20px;
    margin: 0;
}}
.cell-container {{
    {f'background: {card_bg};' if cards else ''}
    color: {body_text};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 16px;
    max-width: 920px;
    margin-left: auto;
    margin-right: auto;
}}
.prompt-in {{
    color: {prompt_in};
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('footnote')}px;
    font-weight: 600;
    margin-bottom: 4px;
}}
.prompt-out {{
    color: {prompt_out};
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('footnote')}px;
    font-weight: 600;
    margin-top: 8px;
    margin-bottom: 4px;
}}
.code-block {{
    background-color: {code_bg};
    color: {body_text};
    border: 1px solid {inner_border};
    border-radius: 6px;
    padding: 12px 14px;
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('body')}px;
    line-height: 1.45;
    overflow: auto;
    margin: 4px 0 8px 0;
}}
.output-stream {{
    background-color: {stream_bg};
    border-left: 3px solid {prompt_in};
    padding: 6px 12px;
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('footnote')}px;
    color: {body_text};
    margin: 4px 0;
}}
.output-stderr {{
    background-color: {stderr_bg};
    border-left: 3px solid {stderr_border};
    padding: 6px 12px;
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('footnote')}px;
    color: {stderr_text};
    margin: 4px 0;
}}
.output-error {{
    background-color: {err_bg};
    border-left: 3px solid {err_text};
    padding: 8px 12px;
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('footnote')}px;
    color: {err_text};
    margin: 4px 0;
}}
.output-img {{
    max-width: 100%;
    height: auto;
    margin: 8px 0;
    background-color: {img_bg};
    border: 1px solid {inner_border};
    border-radius: 4px;
}}
table {{
    border-collapse: collapse;
    margin: 8px 0;
    font-size: {font_px('body')}px;
}}
th, td {{
    border: 1px solid {border};
    padding: 6px 10px;
    text-align: left;
}}
th {{
    background-color: {th_bg};
    font-weight: 600;
}}
table.dataframe {{
    border-collapse: collapse;
    margin: 10px 0;
    font-size: {font_px('body')}px;
    border: 1px solid {border};
}}
table.dataframe th, table.dataframe td {{
    padding: 6px 12px;
    border: 1px solid {inner_border};
}}
table.dataframe th {{
    background-color: {th_bg};
    font-weight: 600;
}}
table.dataframe tbody tr:nth-child(even) {{
    background-color: {even_bg};
}}
.output-raw {{
    background-color: {code_bg};
    color: {body_text};
    border: 1px solid {inner_border};
    border-radius: 6px;
    padding: 12px 14px;
    font-family: "Menlo", "Monaco", "Consolas", "DejaVu Sans Mono", "Courier", monospace;
    font-size: {font_px('body')}px;
    line-height: 1.45;
}}
blockquote {{
    border-left: 3px solid {border};
    color: {quote_text};
    padding-left: 12px;
    margin: 8px 0;
}}
.fold {{
    color: {prompt_in};
    text-decoration: none;
}}
.fold-more, .output-notice {{
    color: {quote_text};
    font-size: {font_px('footnote')}px;
    margin: 4px 0;
}}
.math, .math-block {{
    font-family: "STIX Two Text", "Cambria Math", "Times New Roman", serif;
    font-size: 1.1em;
}}
{callout_css(dark)}
/* Full Pygments HtmlFormatter syntax styles */
{pygments_css}
</style>
"""


def highlight_code(code_str: str, lang: str = "python") -> str:
    """Highlight code string using Pygments; the result is safe HTML."""
    if not code_str:
        return ""
    try:
        import pygments
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import get_lexer_by_name

        lexer = get_lexer_by_name(lang, stripall=False)
        formatter = HtmlFormatter(nowrap=True)
        # Pygments escapes the code and adds only spans, so no sanitizing is needed.
        return pygments.highlight(code_str, lexer, formatter)
    except Exception:  # Unknown language or missing pygments: plain escaped text.
        return html.escape(code_str)


def parse_notebook_dict(nb: Any) -> ParsedNotebook:
    """Validate and normalize a parsed JSON notebook dictionary."""
    if not isinstance(nb, dict):
        raise ValueError("Invalid notebook structure: root must be a JSON object")

    meta = nb.get("metadata")
    if not isinstance(meta, dict):
        meta = {}

    lang_info = meta.get("language_info")
    if not isinstance(lang_info, dict):
        lang_info = {}

    lang_name_raw = lang_info.get("name", "python")
    lang_name = lang_name_raw if isinstance(lang_name_raw, str) and lang_name_raw else "python"

    kernelspec = meta.get("kernelspec")
    if not isinstance(kernelspec, dict):
        kernelspec = {}
    kernel_display = kernelspec.get("display_name")
    kernel_name = (
        kernel_display
        if isinstance(kernel_display, str) and kernel_display
        else lang_name.upper()
    )

    cells_raw = nb.get("cells", [])
    if not isinstance(cells_raw, list):
        raise ValueError("Invalid notebook structure: 'cells' must be a list")

    cells: list[NotebookCellData] = []
    code_count = 0
    md_count = 0

    for raw_cell in cells_raw:
        if not isinstance(raw_cell, dict):
            continue
        cell_type = str(raw_cell.get("cell_type", "code"))
        if cell_type == "code":
            code_count += 1
        elif cell_type == "markdown":
            md_count += 1

        exec_count = raw_cell.get("execution_count")
        if not isinstance(exec_count, int):
            exec_count = None

        outputs_raw = raw_cell.get("outputs", [])
        outputs = [o for o in outputs_raw if isinstance(o, dict)] if isinstance(outputs_raw, list) else []

        att_raw = raw_cell.get("attachments", {})
        attachments: dict[str, dict[str, Any]] = {}
        if isinstance(att_raw, dict):
            for key, bundle in att_raw.items():
                if isinstance(key, str) and isinstance(bundle, dict):
                    attachments[key] = bundle

        cells.append(
            NotebookCellData(
                index=len(cells),
                cell_type=cell_type,
                source=clean_source(raw_cell.get("source", "")),
                execution_count=exec_count,
                outputs=outputs,
                attachments=attachments,
            )
        )

    return ParsedNotebook(
        kernel_name=kernel_name,
        language=lang_name,
        cells=cells,
        code_count=code_count,
        markdown_count=md_count,
    )


def parse_notebook_file(filepath: str) -> ParsedNotebook:
    """Read and parse an .ipynb file, or a Python script with ``# %%`` cells."""
    if filepath.lower().endswith(".py"):
        from .notebook_script import parse_cell_script
        from atbcmder.utils.encoding_utils import detect_text_encoding
        with open(filepath, "rb") as stream:
            raw = stream.read()
        return parse_cell_script(raw.decode(detect_text_encoding(raw)[0], errors="replace"))
    with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
        nb = json.load(fh)
    return parse_notebook_dict(nb)


def _resolve_attachment_bundle(
    name: str,
    attachments: dict[str, dict[str, Any]],
    svg_resources: list[tuple[str, bytes]],
    image_resources: list[tuple[str, bytes]],
) -> Optional[str]:
    """Resolve a notebook cell attachment to a ``cid:`` resource URI."""
    candidates = [name, urllib.parse.unquote(name)]
    bundle: Optional[dict[str, Any]] = None
    for cand in candidates:
        if cand in attachments:
            bundle = attachments[cand]
            break
    if bundle is None:
        return None

    if "image/svg+xml" in bundle:
        svg_str = clean_source(bundle["image/svg+xml"])
        if svg_str.strip():
            cid = f"cid:nb-svg-{len(svg_resources)}"
            svg_resources.append((cid, svg_str.encode("utf-8", errors="replace")))
            return cid

    for mime, subtype in (
        ("image/png", "png"),
        ("image/jpeg", "jpeg"),
        ("image/jpg", "jpeg"),
        ("image/gif", "gif"),
        ("image/webp", "webp"),
    ):
        if mime in bundle:
            payload = clean_source(bundle[mime])
            uri = safe_data_image_uri(subtype, payload)
            if uri is not None:
                compact = uri.split(",", 1)[1]
                try:
                    raw_bytes = base64.b64decode(compact, validate=True)
                except Exception:  # malformed base64 attachment payload; skip embedding image
                    return None
                cid = f"cid:nb-att-{len(image_resources)}"
                image_resources.append((cid, raw_bytes))
                return cid
    return None


def _markdown_to_html(source: str) -> str:
    """Unsanitized HTML of Markdown text from a cell or an output."""
    try:
        if can_use_fast_engine(source):
            body = convert_markdown(source).html
        else:
            body = convert_with_fallback(source, preprocess_gfm).html
        return caption_diagrams(render_callouts(body))
    except Exception as exc:  # a broken cell must not hide the rest of the notebook
        _log.debug("Markdown in a notebook failed to render: %s", exc)
        return f"<p>{html.escape(source).replace(chr(10), '<br/>')}</p>"


def _render_markdown_cell(
    cell: NotebookCellData,
    outline: list[NotebookOutlineEntry],
    svg_resources: list[tuple[str, bytes]],
    image_resources: list[tuple[str, bytes]],
) -> str:
    """Render a markdown cell, resolving cell attachments and indexing heading anchors."""
    raw_html = _markdown_to_html(cell.source)
    headings = 0

    if cell.attachments and "attachment:" in raw_html:
        def _replace_att(match: re.Match[str]) -> str:
            prefix, quote, att_name = match.group(1), match.group(2), match.group(3)
            resolved = _resolve_attachment_bundle(att_name, cell.attachments, svg_resources, image_resources)
            if resolved is None:
                return f"{prefix}{quote}{quote}"
            return f"{prefix}{quote}{resolved}{quote}"

        raw_html = _ATTACHMENT_IMG_RE.sub(_replace_att, raw_html)

    clean_html = sanitize_html(raw_html)

    def _inject_heading_anchor(match: re.Match[str]) -> str:
        open_tag, level_str, inner, close_tag = match.group(1), match.group(2), match.group(3), match.group(4)
        nonlocal headings
        headings += 1
        anchor = f"nb-h-{cell.index}-{headings}"
        title = html.unescape(_TAG_STRIP_RE.sub("", inner)).strip()
        if title:
            outline.append(
                NotebookOutlineEntry(
                    kind="heading",
                    title=title[:60],
                    anchor=anchor,
                    level=int(level_str),
                    cell_index=cell.index,
                )
            )
        return f'<a name="{anchor}"></a>{open_tag}{inner}{close_tag}'

    return _HEADING_TAG_RE.sub(_inject_heading_anchor, clean_html)


def _first_line(source: str) -> str:
    """First non-empty line of a Markdown cell, without its heading marks."""
    line = next((text.strip().lstrip("#").strip() for text in source.splitlines() if text.strip()), "")
    return line if len(line) <= 80 else line[:79] + "…"


def _code_outline_summary(cell: NotebookCellData) -> str:
    """Build a compact outline title for a code cell."""
    if cell.title:
        return cell.title[:60]
    count_tag = f"[{cell.execution_count}]" if cell.execution_count is not None else "[ ]"
    first_line = ""
    for line in cell.source.splitlines():
        stripped = line.strip()
        if stripped:
            first_line = stripped
            break
    if not first_line:
        return f"In {count_tag}"
    if len(first_line) > 48:
        first_line = first_line[:45] + "…"
    return f"In {count_tag}: {first_line}"


def _interactive_kind(data: dict[str, Any]) -> str:
    """Name of the JavaScript library an output needs, or an empty string."""
    for mime in data:
        for marker, name in _INTERACTIVE_MIMES:
            if mime.startswith(marker):
                return name
    page = clean_source(data.get("text/html", ""))
    if "<script" in page.lower():
        lowered = page.lower()
        return next((name for marker, name in _INTERACTIVE_SCRIPTS if marker in lowered), "JavaScript")
    return ""


def _render_output_item(
    out: dict[str, Any],
    *,
    dark: bool,
    svg_resources: list[tuple[str, bytes]],
    invalid_image_label: str,
    folding: NotebookFolding,
    place: tuple[int, int],
) -> str:
    """Render a single Jupyter cell output item safely; *place* is its cell and position."""
    out_type = out.get("output_type", "")

    if out_type == "stream":
        stream_name = str(out.get("name", "stdout")).lower()
        text, more = folding.cut(clean_source(out.get("text", "")), *place)
        colored = ansi_to_html(text, dark=dark)
        css_class = "output-stderr" if stream_name == "stderr" else "output-stream"
        return f'<div class="{css_class}"><pre>{colored}</pre></div>{more}'

    if out_type in ("execute_result", "display_data"):
        data = out.get("data", {})
        if not isinstance(data, dict):
            return ""
        if "image/svg+xml" in data:
            svg_code = clean_source(data["image/svg+xml"])
            if svg_code.strip():
                cid = f"cid:nb-svg-{len(svg_resources)}"
                svg_resources.append((cid, svg_code.encode("utf-8", errors="replace")))
                return f'<p><img class="output-img" src="{cid}" alt="SVG output" /></p>'
        for mime, subtype in (
            ("image/png", "png"),
            ("image/jpeg", "jpeg"),
            ("image/gif", "gif"),
            ("image/webp", "webp"),
        ):
            if mime in data:
                uri = safe_data_image_uri(subtype, clean_source(data[mime]))
                if uri is None:
                    return f'<div class="output-stream"><pre>{html.escape(invalid_image_label)}</pre></div>'
                return f'<p><img class="output-img" src="{html.escape(uri, quote=True)}" /></p>'
        notice = ""
        interactive = _interactive_kind(data)
        if interactive:
            message = safe_tr("This interactive output (%s) is only available in Jupyter.", interactive)
            notice = f'<p class="output-notice">{html.escape(message)}</p>'
        if "text/html" in data:
            html_snippet = sanitize_html(clean_source(data["text/html"]))
            if not interactive or _TAG_STRIP_RE.sub("", html_snippet).strip():
                return f'{notice}<div class="output-html">{html_snippet}</div>'
        if "text/latex" in data:
            formula = _MATH_DELIMITERS_RE.sub("", clean_source(data["text/latex"]))
            return f'{notice}<p class="math-block">{latex_to_html(formula)}</p>'
        if "text/markdown" in data:
            return f'{notice}<div class="output-html">{sanitize_html(_markdown_to_html(clean_source(data["text/markdown"])))}</div>'
        if "text/plain" in data:
            plain_text, more = folding.cut(clean_source(data["text/plain"]), *place)
            colored = ansi_to_html(plain_text, dark=dark)
            return f'{notice}<div class="output-stream"><pre>{colored}</pre></div>{more}'
        return notice

    if out_type == "error":
        traceback = out.get("traceback", [])
        if not isinstance(traceback, list):
            traceback = [traceback] if traceback else []
        raw_tb = "\n".join(str(line) for line in traceback)
        colored_tb = ansi_to_html(raw_tb, dark=dark)
        return f'<div class="output-error"><pre>{colored_tb}</pre></div>'

    return ""


def render_notebook(
    parsed: ParsedNotebook,
    *,
    dark: bool = False,
    show_code: bool = True,
    show_outputs: bool = True,
    invalid_image_label: str = "[Invalid image data]",
    folding: Optional[NotebookFolding] = None,
    check: Callable[[], None] = lambda: None,
) -> RenderedNotebook:
    """Render all cells of *parsed* into sanitized HTML cards, outline entries, and image resources.

    With *folding* the cards carry links that fold cells and long outputs; without
    it everything is shown, as an exported document needs.
    """
    links = folding is not None
    folds = folding if folding is not None else NotebookFolding(expand_all_outputs=True)
    cards_html: list[str] = []
    outline: list[NotebookOutlineEntry] = []
    svg_resources: list[tuple[str, bytes]] = []
    image_resources: list[tuple[str, bytes]] = []

    for cell in parsed.cells:
        check()
        anchor = f"nb-cell-{cell.index}"
        anchor_tag = f'<a name="{anchor}"></a>'

        if cell.cell_type == "markdown":
            md_html = _render_markdown_cell(cell, outline, svg_resources, image_resources)
            toggle = ""
            if cell.index in folds.collapsed:
                md_html = ""
                toggle = f"<p>{folds.heading(cell.index, _first_line(cell.source))}</p>"
            elif links and "\n" in cell.source.strip():
                toggle = f'<p class="fold-more">{folds.heading(cell.index, "")}</p>'
            cards_html.append(f'<div class="cell-container">{anchor_tag}{toggle}{md_html}</div>')
        elif cell.cell_type == "code":
            outline.append(
                NotebookOutlineEntry(
                    kind="code",
                    title=_code_outline_summary(cell),
                    anchor=anchor,
                    level=2,
                    cell_index=cell.index,
                )
            )
            count_tag = f"[{cell.execution_count}]" if cell.execution_count is not None else "[ ]"
            if cell.index in folds.collapsed:
                label = folds.heading(cell.index, _code_outline_summary(cell))
                cards_html.append(
                    f'<div class="cell-container">{anchor_tag}<div class="prompt-in">{label}</div></div>')
                continue
            parts: list[str] = [anchor_tag]
            if show_code:
                highlighted = highlight_code(cell.source, parsed.language)
                prompt = f"In {count_tag}:" + (f" {cell.title}" if cell.title else "")
                shown = folds.heading(cell.index, prompt) if links else html.escape(prompt)
                parts.append(f'<div class="prompt-in">{shown}</div>')
                parts.append(f'<div class="code-block highlight"><pre><code>{highlighted}</code></pre></div>')
            if show_outputs and cell.outputs:
                parts.append(f'<div class="prompt-out">Out {count_tag}:</div>')
                for position, out in enumerate(cell.outputs):
                    rendered_out = _render_output_item(
                        out,
                        dark=dark,
                        svg_resources=svg_resources,
                        invalid_image_label=invalid_image_label,
                        folding=folds,
                        place=(cell.index, position),
                    )
                    if rendered_out:
                        parts.append(rendered_out)
            cards_html.append(f'<div class="cell-container">{"".join(parts)}</div>' if len(parts) > 1 else "")
        elif cell.cell_type == "raw":
            cards_html.append(
                f'<div class="cell-container">{anchor_tag}'
                f'<div class="output-raw"><pre><code>{html.escape(cell.source)}</code></pre></div></div>'
            )
        else:
            cards_html.append("")

    return RenderedNotebook(
        cards=cards_html,
        outline=outline,
        svg_resources=svg_resources,
        image_resources=image_resources,
    )


def rasterize_svg_to_image(
    svg_bytes: bytes,
    *,
    max_width: int = 860,
    default_size: tuple[int, int] = (480, 320),
) -> Optional[QImage]:
    """Rasterize SVG markup into an ARGB32 QImage using ``QSvgRenderer``."""
    if not svg_bytes:
        return None
    renderer = QSvgRenderer(QByteArray(svg_bytes))
    if not renderer.isValid():
        return None

    size: QSize = renderer.defaultSize()
    w = size.width() if size.width() > 0 else default_size[0]
    h = size.height() if size.height() > 0 else default_size[1]
    if w > max_width:
        scale = max_width / float(w)
        w = max_width
        h = max(16, int(round(h * scale)))
    w = max(16, min(w, 1600))
    h = max(16, min(h, 1600))

    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        renderer.render(painter)
    finally:
        painter.end()
    return image


def export_notebook_to_python(parsed: ParsedNotebook) -> str:
    """Export a parsed notebook to a percent-formatted Python script (``# %%``)."""
    chunks: list[str] = [f"# Kernel: {parsed.kernel_name} ({parsed.language})", ""]
    for cell in parsed.cells:
        if cell.cell_type == "markdown":
            chunks.append("# %% [markdown]")
            for line in cell.source.splitlines():
                chunks.append(f"# {line}" if line else "#")
            chunks.append("")
        elif cell.cell_type == "code":
            chunks.append(f"# %% {cell.title}".rstrip())
            chunks.append(cell.source.rstrip("\n"))
            chunks.append("")
        elif cell.cell_type == "raw":
            chunks.append("# %% [raw]")
            for line in cell.source.splitlines():
                chunks.append(f"# {line}" if line else "#")
            chunks.append("")
    return "\n".join(chunks).rstrip() + "\n"


def _guess_image_mime(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def export_notebook_to_html(
    parsed: ParsedNotebook,
    *,
    dark: bool = False,
    show_code: bool = True,
    show_outputs: bool = True,
    title: str = "Notebook",
) -> str:
    """Export a self-contained HTML document with embedded styles and inline image data URIs."""
    rendered = render_notebook(
        parsed,
        dark=dark,
        show_code=show_code,
        show_outputs=show_outputs,
    )
    body = rendered.cards_html
    for cid, svg_bytes in rendered.svg_resources:
        b64 = base64.b64encode(svg_bytes).decode("ascii")
        body = body.replace(f'src="{cid}"', f'src="data:image/svg+xml;base64,{b64}"')
    for cid, img_bytes in rendered.image_resources:
        mime = _guess_image_mime(img_bytes)
        b64 = base64.b64encode(img_bytes).decode("ascii")
        body = body.replace(f'src="{cid}"', f'src="data:{mime};base64,{b64}"')

    css = build_notebook_css(dark)
    return (
        "<!DOCTYPE html>\n"
        f'<html><head><meta charset="utf-8" /><title>{html.escape(title)}</title>{css}</head>'
        f"<body>{body}</body></html>\n"
    )
