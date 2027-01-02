"""Markdown to HTML conversion for the viewer panels.

``markdown-it-py`` (CommonMark and GitHub tables) does the work. Python-Markdown takes
over when it is not installed, and for documents that use syntax only Python-Markdown
knows. The result is *unsanitized*: callers pass it through
:func:`~.html_sanitizer.sanitize_html` before showing it.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Optional

from .latex_text import latex_to_html

TASK_DONE_HTML = (
    '<input type="checkbox" checked="checked" disabled="disabled" />'
    '<span class="task-glyph task-done">☑</span> '
)
TASK_TODO_HTML = (
    '<input type="checkbox" disabled="disabled" />'
    '<span class="task-glyph task-todo">☐</span> '
)

_TAG_RE = re.compile(r"<[^>]*>")
_SLUG_DROP_RE = re.compile(r"[^\w\- ]+")
_TASK_RE = re.compile(r"\[([ xX])\][ \t]+")
#: Abbreviation definitions and Markdown inside HTML blocks are Python-Markdown syntax.
_PYTHON_MARKDOWN_ONLY_RE = re.compile(
    r"""^[ ]{0,3}\*\[[^\]\n]+\]:|<\w+[^>\n]*\smarkdown=["']?(?:1|block|span)\b""", re.MULTILINE)
#: ``# Title {#custom-id}``
_HEADING_ID_RE = re.compile(r"[ \t]*\{:?[ \t]*#([\w.:\-]+)[^{}]*\}[ \t]*$")


@dataclass(frozen=True)
class Heading:
    """A document heading with the 1-based source line it starts on."""

    level: int
    name: str
    anchor: str
    line: Optional[int] = None


@dataclass
class ConvertedMarkdown:
    """Unsanitized HTML and the headings found at the top level of the document."""

    html: str
    headings: list[Heading] = field(default_factory=list)


def heading_slug(name: str) -> str:
    """Anchor for a heading title; keeps non-Latin letters, as GitHub does."""
    return _SLUG_DROP_RE.sub("", name.strip().lower()).replace(" ", "-")


class AnchorAllocator:
    """Gives repeated heading titles distinct anchors (``usage``, ``usage-1``, ...)."""

    def __init__(self) -> None:
        self._used: set[str] = set()
        self._next: dict[str, int] = {}

    def allocate(self, base: str) -> str:
        base = base or "section"
        candidate = base
        while candidate in self._used:
            number = self._next.get(base, 0) + 1
            self._next[base] = number
            candidate = f"{base}-{number}"
        self._used.add(candidate)
        return candidate


def nest_headings(headings: list[Heading]) -> list[dict[str, Any]]:
    """Turn a flat heading list into the outline tree used by the Markdown panel."""
    roots: list[dict[str, Any]] = []
    stack: list[dict[str, Any]] = []
    for heading in headings:
        token: dict[str, Any] = {
            "level": heading.level, "id": heading.anchor, "name": heading.name, "children": [],
        }
        if heading.line is not None:
            token["line"] = heading.line
        while stack and stack[-1]["level"] >= heading.level:
            stack.pop()
        (stack[-1]["children"] if stack else roots).append(token)
        stack.append(token)
    return roots


def _render_inline_math(_renderer: Any, tokens: list[Any], index: int, _options: Any, _env: Any) -> str:
    return f'<span class="math">{latex_to_html(tokens[index].content)}</span>'


def _render_math_block(_renderer: Any, tokens: list[Any], index: int, _options: Any, _env: Any) -> str:
    return f'<p class="math-block" align="center">{latex_to_html(tokens[index].content)}</p>\n'


@lru_cache(maxsize=1)
def _parser() -> Any:
    """The shared markdown-it parser, or ``None`` when it is not installed."""
    try:
        from markdown_it import MarkdownIt
        from mdit_py_plugins.deflist import deflist_plugin
        from mdit_py_plugins.dollarmath import dollarmath_plugin
        from mdit_py_plugins.footnote import footnote_plugin
    except ImportError:
        return None
    # Raw HTML passes through: the allowlist sanitizer decides what survives.
    parser = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    parser.use(footnote_plugin).use(deflist_plugin)
    # No spaces inside and no digits around the dollar signs: "$5 and $6" is not a formula.
    parser.use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True)
    for rule in ("math_inline", "math_inline_double"):
        parser.add_render_rule(rule, _render_inline_math)
    for rule in ("math_block", "math_block_label"):
        parser.add_render_rule(rule, _render_math_block)
    parser.add_render_rule("s_open", lambda *_args: "<del>")
    parser.add_render_rule("s_close", lambda *_args: "</del>")
    return parser


def _plain_text(inline: Any) -> str:
    """Text of an inline token without markup."""
    parts: list[str] = []
    for child in inline.children or ():
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif child.type == "image":
            parts.append(child.content)
    return "".join(parts).strip()


def _strip_custom_anchor(inline: Any) -> Optional[str]:
    """Remove a trailing ``{#id}`` from a heading and return the id."""
    last = inline.children[-1] if inline.children else None
    if last is None or last.type != "text":
        return None
    match = _HEADING_ID_RE.search(last.content)
    if match is None:
        return None
    last.content = last.content[:match.start()]
    return match.group(1)


def _mark_task(inline: Any) -> None:
    """Replace a leading ``[x]`` of a list item by a check box."""
    first = inline.children[0] if inline.children else None
    if first is None or first.type != "text":
        return
    match = _TASK_RE.match(first.content)
    if match is None:
        return
    first.content = first.content[match.end():]
    box = first.copy(type="html_inline", content=TASK_TODO_HTML if match.group(1) == " " else TASK_DONE_HTML)
    inline.children.insert(0, box)


def _convert_with_python_markdown(source: str) -> ConvertedMarkdown:
    import markdown

    converter = markdown.Markdown(extensions=["extra", "tables", "fenced_code", "toc", "sane_lists"])
    rendered = converter.convert(source)
    headings: list[Heading] = []

    def _walk(tokens: list[dict[str, Any]]) -> None:
        for token in tokens:
            headings.append(Heading(int(token["level"]), html.unescape(token["name"]), token["id"]))
            _walk(token.get("children", []))

    _walk(getattr(converter, "toc_tokens", []))
    return ConvertedMarkdown(rendered, headings)


def can_use_fast_engine(source: str) -> bool:
    """True when markdown-it is installed and understands all the syntax in *source*."""
    return _parser() is not None and _PYTHON_MARKDOWN_ONLY_RE.search(source) is None


def convert_markdown(source: str) -> ConvertedMarkdown:
    """Convert *source* with markdown-it; check :func:`can_use_fast_engine` first."""
    parser = _parser()
    env: dict[str, Any] = {}
    tokens = parser.parse(source, env)
    headings: list[Heading] = []
    anchors = AnchorAllocator()
    for index, token in enumerate(tokens):
        if token.type == "fence" and token.info.strip().lower() == "math":
            token.type = "math_block"
        elif token.type == "heading_open":
            inline = tokens[index + 1]
            custom = _strip_custom_anchor(inline)
            name = _plain_text(inline)
            anchor = anchors.allocate(custom or heading_slug(name))
            token.attrs["id"] = anchor
            if token.level == 0:
                headings.append(Heading(int(token.tag[1]), name, anchor, token.map[0] + 1))
        elif token.type == "list_item_open" and index + 2 < len(tokens):
            if tokens[index + 2].type == "inline":
                _mark_task(tokens[index + 2])
    return ConvertedMarkdown(parser.renderer.render(tokens, parser.options, env), headings)


def convert_with_fallback(source: str, prepare: Callable[[str], str]) -> ConvertedMarkdown:
    """Convert *source* with Python-Markdown, then as plain text if that is missing too.

    *prepare* rewrites the GFM syntax Python-Markdown does not know.
    """
    try:
        return _convert_with_python_markdown(prepare(source))
    except ImportError:
        return ConvertedMarkdown(f"<pre>{html.escape(source)}</pre>")
