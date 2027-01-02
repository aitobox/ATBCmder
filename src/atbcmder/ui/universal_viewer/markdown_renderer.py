"""Markdown rendering pipeline: YAML frontmatter, GFM task lists/strikethrough,
Pygments fenced-code highlighting, exact heading line tracking, and safe HTML assembly.
"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterator, Optional

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px
from .html_sanitizer import HtmlSanitizer, sanitize_html
from .markdown_blocks import CalloutRenderer, callout_css, caption_diagrams
from .markdown_engine import (
    TASK_DONE_HTML,
    TASK_TODO_HTML,
    ConvertedPiece,
    Heading,
    can_use_fast_engine,
    convert_in_pieces,
    convert_in_pieces_with_fallback,
    nest_headings,
)

_log = logging.getLogger(__name__)

_FENCE_OPEN_RE = re.compile(r"^([ \t]{0,3})(`{3,}|~{3,})(.*)$")
_ATX_HEADING_RE = re.compile(r"^[ \t]{0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+[ \t]*)?$")
_SETEXT_H1_RE = re.compile(r"^[ \t]{0,3}=+[ \t]*$")
_SETEXT_H2_RE = re.compile(r"^[ \t]{0,3}-+[ \t]*$")
_TASK_ITEM_RE = re.compile(r"^([ \t]*(?:[-*+]|\d+\.)[ \t]+)\[([ xX])\][ \t]+(.*)$")
_STRIKE_RE = re.compile(r"(?<!~)~~(?!~|\s)(.+?)(?<!\s)~~(?!~)")
_INLINE_CODE_SPLIT_RE = re.compile(r"(`+[^`]*?`+)")
_PRE_CODE_RE = re.compile(
    r'<pre><code(?:\s+class="language-([^"]+)")?>(.*?)</code></pre>',
    re.DOTALL,
)


@dataclass
class RenderedMarkdown:
    """Result of rendering raw Markdown text into sanitized preview HTML and outline metadata."""

    body_html: str
    toc_tokens: list[dict[str, Any]] = field(default_factory=list)
    frontmatter: list[tuple[str, str]] = field(default_factory=list)
    body_line_offset: int = 0


def _stringify_yaml_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ", ".join(_stringify_yaml_value(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}: {_stringify_yaml_value(v)}" for k, v in value.items())
    return str(value)


def extract_yaml_frontmatter(source: str) -> tuple[list[tuple[str, str]], str, int]:
    """Extract leading YAML frontmatter delimited by ``---`` lines.

    Returns ``(metadata_pairs, remaining_body, frontmatter_line_count)``.
    If no valid YAML mapping frontmatter is present, returns ``([], source, 0)``.
    """
    text = source.lstrip("\ufeff")
    if not text.startswith("---"):
        return [], text, 0
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return [], text, 0

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        stripped = lines[idx].strip()
        if stripped in ("---", "..."):
            end_idx = idx
            break

    if end_idx is None:
        return [], text, 0

    yaml_text = "".join(lines[1:end_idx])
    try:
        import yaml
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        parsed = yaml.load(yaml_text, Loader=loader)
    except Exception:  # invalid YAML frontmatter or PyYAML unavailable; treat as body text
        return [], text, 0

    if not isinstance(parsed, dict) or not parsed:
        return [], text, 0

    items = [(str(k), _stringify_yaml_value(v)) for k, v in parsed.items()]
    remaining = "".join(lines[end_idx + 1 :])
    return items, remaining, end_idx + 1


def extract_heading_lines(body: str, line_offset: int = 0) -> list[tuple[int, str, int]]:
    """Return ``(level, raw_title, 1-based line_number)`` for every heading in *body*."""
    lines = body.splitlines()
    headings: list[tuple[int, str, int]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if in_fence:
            stripped = line.lstrip(" \t")
            if stripped.startswith(fence_char * fence_len) and stripped.strip(fence_char + " \t") == "":
                in_fence = False
            i += 1
            continue

        fence_match = _FENCE_OPEN_RE.match(line)
        if fence_match:
            in_fence = True
            fence_char = fence_match.group(2)[0]
            fence_len = len(fence_match.group(2))
            i += 1
            continue

        atx = _ATX_HEADING_RE.match(line)
        if atx:
            level = len(atx.group(1))
            title = atx.group(2).strip()
            headings.append((level, title, line_offset + i + 1))
            i += 1
            continue

        # Setext heading: non-empty line followed by === or ---
        if i + 1 < n and line.strip() and not line.lstrip().startswith(("#", ">", "-", "*", "+")):
            next_line = lines[i + 1]
            if _SETEXT_H1_RE.match(next_line):
                headings.append((1, line.strip(), line_offset + i + 1))
                i += 2
                continue
            if _SETEXT_H2_RE.match(next_line):
                headings.append((2, line.strip(), line_offset + i + 1))
                i += 2
                continue

        i += 1

    return headings


def attach_heading_line_numbers(
    toc_tokens: list[dict[str, Any]],
    heading_lines: list[tuple[int, str, int]],
) -> None:
    """Annotate each TOC token dict in-place with exact 1-based ``line`` numbers."""
    cursor = 0
    total = len(heading_lines)

    def _walk(tokens: list[dict[str, Any]]) -> None:
        nonlocal cursor
        for tok in tokens:
            tok_level = int(tok.get("level", 0) or 0)
            tok_name = str(tok.get("name", "")).strip()
            matched_line: int | None = None

            # Search forward from cursor to keep duplicate heading names in exact document order
            for probe in range(cursor, total):
                lvl, raw_title, line_no = heading_lines[probe]
                if tok_level == 0 or lvl == tok_level:
                    matched_line = line_no
                    cursor = probe + 1
                    break

            if matched_line is None and tok_name:
                for probe in range(total):
                    _lvl, raw_title, line_no = heading_lines[probe]
                    if tok_name in raw_title or raw_title in tok_name:
                        matched_line = line_no
                        break

            if matched_line is not None:
                tok["line"] = matched_line

            children = tok.get("children", [])
            if children:
                _walk(children)

    _walk(toc_tokens)


def _apply_strikethrough(line: str) -> str:
    """Replace ``~~text~~`` with ``<del>text</del>`` outside inline code spans."""
    parts = _INLINE_CODE_SPLIT_RE.split(line)
    for idx in range(0, len(parts), 2):
        parts[idx] = _STRIKE_RE.sub(r"<del>\1</del>", parts[idx])
    return "".join(parts)


def preprocess_gfm(body: str) -> str:
    """Transform GFM task-list checkboxes and ``~~strikethrough~~`` outside fenced code."""
    lines = body.splitlines(keepends=True)
    out: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for raw_line in lines:
        line_no_eol = raw_line.rstrip("\r\n")
        eol = raw_line[len(line_no_eol) :]

        if in_fence:
            stripped = line_no_eol.lstrip(" \t")
            if stripped.startswith(fence_char * fence_len) and stripped.strip(fence_char + " \t") == "":
                in_fence = False
            out.append(raw_line)
            continue

        fence_match = _FENCE_OPEN_RE.match(line_no_eol)
        if fence_match:
            in_fence = True
            fence_char = fence_match.group(2)[0]
            fence_len = len(fence_match.group(2))
            out.append(raw_line)
            continue

        task_match = _TASK_ITEM_RE.match(line_no_eol)
        if task_match:
            prefix, mark, rest = task_match.group(1), task_match.group(2), task_match.group(3)
            rest_styled = _apply_strikethrough(rest)
            box = TASK_DONE_HTML if mark.lower() == "x" else TASK_TODO_HTML
            out.append(f"{prefix}{box}{rest_styled}{eol}")
        else:
            out.append(f"{_apply_strikethrough(line_no_eol)}{eol}")

    return "".join(out)


def highlight_fenced_code_blocks(
    html_body: str, is_dark: bool, check: Callable[[], None] = lambda: None
) -> str:
    """Apply Pygments inline-style syntax highlighting to fenced ``<pre><code>`` blocks."""
    try:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import get_lexer_by_name
        from pygments.util import ClassNotFound
    except ImportError:
        return html_body

    style_name = "monokai" if is_dark else "default"
    formatter = HtmlFormatter(nowrap=True, noclasses=True, style=style_name)

    def _replace(match: re.Match[str]) -> str:
        check()
        lang = (match.group(1) or "").strip()
        code_html = match.group(2)
        if not lang:
            return match.group(0)
        code_text = html.unescape(code_html)
        try:
            lexer = get_lexer_by_name(lang, stripnl=False)
        except ClassNotFound:
            return match.group(0)
        try:
            highlighted = highlight(code_text, lexer, formatter)
        except Exception as exc:
            _log.debug("Pygments preview highlighting failed for %s: %s", lang, exc)
            return match.group(0)
        safe_lang = html.escape(lang, quote=True)
        return f'<pre class="codehilite"><code class="language-{safe_lang}">{highlighted}</code></pre>'

    return _PRE_CODE_RE.sub(_replace, html_body)


def render_frontmatter_card_html(items: list[tuple[str, str]]) -> str:
    """Build a compact metadata card table for YAML frontmatter."""
    if not items:
        return ""
    title = html.escape(tr("Frontmatter"))
    rows = "".join(
        f'<tr><td class="fm-key">{html.escape(k)}</td>'
        f'<td class="fm-val">{html.escape(v)}</td></tr>'
        for k, v in items
    )
    return (
        f'<div class="frontmatter-card">'
        f'<div class="fm-title">{title}</div>'
        f'<table class="fm-table"><tbody>{rows}</tbody></table>'
        f"</div>"
    )


#: Receives the preview HTML of some blocks, their 0-based first line, and how many characters are done.
OnPiece = Callable[[str, int, int], None]


def render_markdown(
    source: str,
    *,
    is_dark: bool = False,
    on_piece: Optional[OnPiece] = None,
    check: Callable[[], None] = lambda: None,
) -> RenderedMarkdown:
    """Render *source* Markdown into sanitized preview HTML with GFM, Pygments, and TOC lines.

    *on_piece* gets the preview as it grows, so that the start of a long document can be
    shown early; the pieces joined are the whole preview. *check* may raise to stop.
    """
    frontmatter, body, line_offset = extract_yaml_frontmatter(source)
    done_before = len(source) - len(body)
    fast = can_use_fast_engine(body, check)
    converted: Iterator[ConvertedPiece] = (
        convert_in_pieces(body, check=check) if fast
        else convert_in_pieces_with_fallback(body, preprocess_gfm, check=check))

    out: list[str] = []
    headings: list[Heading] = []
    sanitizer = HtmlSanitizer()
    callouts = CalloutRenderer()

    def add(markup: str, line: int, consumed: int) -> None:
        # Pygments escapes the code it colours, so its bulky output skips the sanitizer.
        markup = highlight_fenced_code_blocks(markup, is_dark=is_dark, check=check)
        if markup:
            out.append(markup)
            if on_piece is not None:
                on_piece(markup, line, consumed)

    add(sanitize_html(render_frontmatter_card_html(frontmatter)), 0, done_before)
    for piece in converted:
        check()
        add(sanitizer.feed(caption_diagrams(callouts.feed(piece.html))),
            line_offset + piece.line, done_before + piece.consumed)
        headings.extend(piece.headings)
    add(sanitizer.feed(callouts.finish()) + sanitizer.finish(), source.count("\n"), len(source))

    if fast:
        headings = [replace(heading, line=(heading.line or 0) + line_offset) for heading in headings]
    toc_tokens = nest_headings(headings)
    if not fast:
        attach_heading_line_numbers(toc_tokens, extract_heading_lines(body, line_offset=line_offset))
    return RenderedMarkdown(
        body_html="".join(out),
        toc_tokens=toc_tokens,
        frontmatter=frontmatter,
        body_line_offset=line_offset,
    )


def build_markdown_css(is_dark: bool) -> str:
    """Build theme-aware stylesheet for rendered Markdown preview and HTML/PDF export."""
    if is_dark:
        body_fg = "#e6edf3"
        body_bg = "#161b22"
        card_bg = "#1c222b"
        card_border = "#30363d"
        heading_fg = "#f0f6fc"
        code_bg = "#262c36"
        code_border = "#3d444d"
        row_even_bg = "#21262e"
        quote_fg = "#9da7b3"
        quote_bg = "#21262e"
        quote_border = "#3d4b60"
        link_fg = "#58a6ff"
        fm_bg = "#21262e"
        fm_key_fg = "#8b949e"
        done_fg = "#4ade80"
    else:
        body_fg = "#24292e"
        body_bg = "#f6f8fa"
        card_bg = "#ffffff"
        card_border = "#d0d7de"
        heading_fg = "#1f2328"
        code_bg = "#f6f8fa"
        code_border = "#eaecef"
        row_even_bg = "#fcfcfc"
        quote_fg = "#57606a"
        quote_bg = "#f6f8fa"
        quote_border = "#d0d7de"
        link_fg = "#0969da"
        fm_bg = "#f6f8fa"
        fm_key_fg = "#57606a"
        done_fg = "#1a7f37"

    return f"""
<style>
body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {body_fg};
    background-color: {body_bg};
    padding: 24px;
    margin: 0;
}}
.markdown-body {{
    background-color: {card_bg};
    color: {body_fg};
    border: 1px solid {card_border};
    border-radius: 8px;
    padding: 32px 40px;
    margin: 0 auto;
    max-width: 880px;
}}
.frontmatter-card {{
    background-color: {fm_bg};
    border: 1px solid {card_border};
    border-radius: 6px;
    padding: 10px 14px;
    margin-bottom: 20px;
}}
.fm-title {{
    font-size: {font_px('caption')}px;
    font-weight: 600;
    color: {fm_key_fg};
    text-transform: uppercase;
    margin-bottom: 6px;
}}
.fm-table {{
    border-collapse: collapse;
    width: 100%;
    margin: 0;
}}
.fm-table td {{
    border: 0;
    border-top: 1px solid {code_border};
    padding: 4px 8px;
    font-size: {font_px('footnote')}px;
}}
.fm-key {{
    color: {fm_key_fg};
    font-weight: 600;
    width: 28%;
}}
.fm-val {{
    color: {body_fg};
}}
h1, h2, h3, h4, h5, h6 {{
    color: {heading_fg};
    margin-top: 24px;
    margin-bottom: 14px;
    font-weight: 600;
}}
h1 {{ font-size: 2em; border-bottom: 1px solid {card_border}; padding-bottom: 0.3em; }}
h2 {{ font-size: 1.5em; border-bottom: 1px solid {card_border}; padding-bottom: 0.3em; }}
h3 {{ font-size: 1.25em; }}
h4 {{ font-size: 1em; }}
p {{
    margin-top: 0;
    margin-bottom: 16px;
}}
del {{
    color: {quote_fg};
    text-decoration: line-through;
}}
.task-glyph {{
    font-size: 1.05em;
    margin-right: 2px;
}}
.task-done {{
    color: {done_fg};
}}
.task-todo {{
    color: {quote_fg};
}}
code {{
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: 0.9em;
    color: {body_fg};
    background-color: {code_bg};
    padding: 2px 6px;
    border-radius: 4px;
    border: 1px solid {code_border};
}}
pre {{
    background-color: {code_bg};
    color: {body_fg};
    border: 1px solid {card_border};
    border-radius: 6px;
    padding: 16px;
    overflow: auto;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('body')}px;
    line-height: 1.45;
}}
pre code {{
    background: transparent;
    color: {body_fg};
    padding: 0;
    border: 0;
}}
ul, ol {{
    margin-top: 0;
    margin-bottom: 16px;
    padding-left: 2em;
}}
li {{
    margin-bottom: 4px;
}}
table {{
    border-collapse: collapse;
    width: 100%;
    margin-top: 12px;
    margin-bottom: 16px;
}}
th, td {{
    border: 1px solid {card_border};
    color: {body_fg};
    padding: 8px 12px;
    text-align: left;
}}
th {{
    background-color: {code_bg};
    color: {heading_fg};
    font-weight: 600;
}}
tr:nth-child(even) td {{
    background-color: {row_even_bg};
}}
blockquote {{
    border-left: 4px solid {quote_border};
    padding: 4px 16px;
    color: {quote_fg};
    margin: 16px 0;
    background-color: {quote_bg};
}}
hr {{
    border: 0;
    height: 1px;
    background-color: {card_border};
    margin: 24px 0;
}}
img {{
    max-width: 100%;
    height: auto;
    border-radius: 4px;
}}
a {{
    color: {link_fg};
    text-decoration: none;
}}
.math, .math-block {{
    font-family: "STIX Two Text", "Cambria Math", "Times New Roman", serif;
    font-size: 1.1em;
}}
.block-caption {{
    color: {quote_fg};
    font-size: {font_px('caption')}px;
    margin-bottom: 4px;
}}
{callout_css(is_dark)}
</style>
"""


def build_full_markdown_html(body_html: str, *, is_dark: bool = False, title: str = "") -> str:
    """Assemble a self-contained HTML document for QTextBrowser and HTML export."""
    css = build_markdown_css(is_dark)
    title_tag = f"<title>{html.escape(title)}</title>" if title else ""
    return (
        f'<!DOCTYPE html><html><head><meta charset="utf-8">{title_tag}{css}</head>'
        f'<body><div class="markdown-body">{body_html}</div></body></html>'
    )
