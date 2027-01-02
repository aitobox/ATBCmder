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
from typing import Any, Callable, Iterator, Optional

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
#: Lines that may define a link target or a footnote which text further up refers to.
_DEFINITION_RE = re.compile(
    r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)*\[[^\]\n]+\]:", re.MULTILINE)
#: Python-Markdown numbers footnotes per document and parses ``markdown="1"`` blocks as a whole.
_PYTHON_MARKDOWN_WHOLE_RE = re.compile(
    r"""^[ ]{0,3}\[\^[^\]\n]+\]:|<\w+[^>\n]*\smarkdown=""", re.MULTILINE)
_FENCE_RE = re.compile(r"[ ]{0,3}(`{3,}|~{3,})")
_BOUNDARY_HEADING_RE = re.compile(r"#{1,6}[ \t]")
_PLAIN_DEFINITION_RE = re.compile(r"[ ]{0,3}\*?\[[^\]\n]+\]:")
_RAW_BLOCK_TAG_RE = re.compile(
    r"<(/?)(?:div|details|table|blockquote|center|section|article|figure|ul|ol|dl|pre|form|script|style)\b",
    re.IGNORECASE)
#: ``# Title {#custom-id}``
_HEADING_ID_RE = re.compile(r"[ \t]*\{:?[ \t]*#([\w.:\-]+)[^{}]*\}[ \t]*$")


#: About this much source is converted at a time.
PIECE_CHARS = 16 * 1024
#: Text a regular expression scans in one go; it keeps the interpreter lock meanwhile.
_SCAN_CHARS = 256 * 1024

Check = Callable[[], None]


def _no_check() -> None:
    """Used where nobody can cancel."""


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


@dataclass
class ConvertedPiece(ConvertedMarkdown):
    """Some consecutive blocks; the pieces of a document joined are the whole conversion."""

    #: 0-based source line of the first block.
    line: int = 0
    #: How much of the source is done after this piece.
    consumed: int = 0


def _found(pattern: re.Pattern[str], source: str, check: Check) -> bool:
    """Whether the single-line *pattern* occurs in *source*."""
    start = 0
    while start < len(source):
        check()
        newline = source.find("\n", start + _SCAN_CHARS)
        end = len(source) if newline < 0 else newline + 1
        if pattern.search(source, start, end) is not None:
            return True
        start = end
    return False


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


def _line_start(text: str, number: int) -> int:
    """Offset of the 0-based line *number*."""
    offset = 0
    for _ in range(number):
        offset = text.index("\n", offset) + 1
    return offset


def _last_block(tokens: list[Any], end: int) -> int:
    """Index of the token that opens the last top-level block of ``tokens[:end]``."""
    return next(i for i in range(end - 1, -1, -1) if tokens[i].level == 0 and tokens[i].nesting >= 0)


@dataclass
class _BlockGroup:
    tokens: list[Any]
    line: int
    consumed: int


def _block_groups(parser: Any, source: str, env: dict[str, Any], size: int, check: Check) -> Iterator[_BlockGroup]:
    """Block-level tokens of *source*, parsed a window at a time.

    Later text can only change the last top-level block of a window. That block starts
    the next window, so the groups hold the tokens that parsing everything at once gives.
    """
    start = line = 0
    window_size = size
    while start < len(source):
        check()
        # Link definitions and paragraphs never continue after an empty line.
        gap = source.find("\n\n", start + window_size)
        end = len(source) if gap < 0 else gap + 2
        window = source[start:end]
        tokens: list[Any] = []
        parser.block.parse(window, parser, env, tokens)
        if end < len(source) and tokens:
            last = _last_block(tokens, len(tokens))
            if last and tokens[last - 1].type == "dl_close":
                last = _last_block(tokens, last)  # the next term may still join this list
            if last == 0 or not tokens[last].map:
                window_size *= 2  # one block fills the whole window
                continue
            lines = tokens[last].map[0]
            tokens = tokens[:last]
            end = start + _line_start(window, lines)
        else:
            lines = window.count("\n")
        if tokens:
            yield _BlockGroup(tokens, line, end)
        start, line, window_size = end, line + lines, size


class _PieceConverter:
    """Turns block tokens into HTML; anchors and footnotes are numbered across the document."""

    def __init__(self, parser: Any, env: dict[str, Any]) -> None:
        self._parser = parser
        self._env = env
        self._anchors = AnchorAllocator()
        ruler = parser.core.ruler
        rules = dict(zip(ruler.get_active_rules(), ruler.getRules(""), strict=True))
        self._footnotes_rule = rules["footnote_tail"]
        self._inline_rules = [
            rule for name, rule in rules.items() if name not in ("normalize", "block", "footnote_tail")]
        self._footnote_tokens: list[Any] = []

    def convert(self, group: _BlockGroup) -> ConvertedPiece:
        state = self._state(group.tokens)
        for rule in self._inline_rules:
            rule(state)
        tokens = self._set_footnotes_aside(state.tokens)
        markup, headings = self._render(tokens, group.line)
        return ConvertedPiece(markup, headings, group.line, group.consumed)

    def footnotes(self) -> str:
        """The footnote list that ends the document, or nothing."""
        if "footnotes" not in self._env:
            return ""
        state = self._state(self._footnote_tokens)
        self._footnotes_rule(state)
        return self._render(state.tokens, 0)[0]

    def _state(self, tokens: list[Any]) -> Any:
        from markdown_it.rules_core import StateCore

        return StateCore("", self._parser, self._env, tokens)

    def _set_footnotes_aside(self, tokens: list[Any]) -> list[Any]:
        if not any(token.type == "footnote_reference_open" for token in tokens):
            return tokens
        kept: list[Any] = []
        inside = False
        for token in tokens:
            inside = inside or token.type == "footnote_reference_open"
            (self._footnote_tokens if inside else kept).append(token)
            if token.type == "footnote_reference_close":
                inside = False
        return kept

    def _render(self, tokens: list[Any], line: int) -> tuple[str, list[Heading]]:
        headings: list[Heading] = []
        for index, token in enumerate(tokens):
            if token.type == "fence" and token.info.strip().lower() == "math":
                token.type = "math_block"
            elif token.type == "heading_open":
                inline = tokens[index + 1]
                custom = _strip_custom_anchor(inline)
                name = _plain_text(inline)
                anchor = self._anchors.allocate(custom or heading_slug(name))
                token.attrs["id"] = anchor
                if token.level == 0:
                    headings.append(Heading(int(token.tag[1]), name, anchor, line + token.map[0] + 1))
            elif token.type == "list_item_open" and index + 2 < len(tokens):
                if tokens[index + 2].type == "inline":
                    _mark_task(tokens[index + 2])
        return self._parser.renderer.render(tokens, self._parser.options, self._env), headings


def can_use_fast_engine(source: str, check: Check = _no_check) -> bool:
    """True when markdown-it is installed and understands all the syntax in *source*."""
    return _parser() is not None and not _found(_PYTHON_MARKDOWN_ONLY_RE, source, check)


def convert_in_pieces(
    source: str, *, size: int = PIECE_CHARS, check: Check = _no_check
) -> Iterator[ConvertedPiece]:
    """Convert *source* with markdown-it; check :func:`can_use_fast_engine` first."""
    parser = _parser()
    env: dict[str, Any] = {}
    source = source.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "\ufffd")
    groups: Any = _block_groups(parser, source, env, size, check)
    if len(source) > size and _found(_DEFINITION_RE, source, check):
        groups = list(groups)  # text may refer to definitions that come later
    converter = _PieceConverter(parser, env)
    for group in groups:
        check()
        yield converter.convert(group)
    footnotes = converter.footnotes()
    if footnotes:
        yield ConvertedPiece(footnotes, [], source.count("\n"), len(source))


def convert_markdown(source: str) -> ConvertedMarkdown:
    """Convert *source* with markdown-it in one go; check :func:`can_use_fast_engine` first."""
    pieces = list(convert_in_pieces(source, size=max(1, len(source))))
    return ConvertedMarkdown(
        "".join(piece.html for piece in pieces), [heading for piece in pieces for heading in piece.headings])


def _split_plainly(source: str, size: int, check: Check) -> tuple[list[tuple[str, int]], str]:
    """Cut *source* before headings for Python-Markdown, outside of code and raw HTML blocks.

    Returns the parts with their first lines, and the link and abbreviation definitions.
    """
    parts: list[tuple[str, int]] = []
    definitions: list[str] = []
    fence = ""
    comment = after_blank = False
    depth = start = offset = first_line = 0
    for number, line in enumerate(source.splitlines(keepends=True)):
        if number % 2048 == 0:
            check()
        opening = _FENCE_RE.match(line)
        if fence:
            if opening and opening[1].startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif comment:
            comment = "-->" not in line
        elif opening:
            fence = opening[1]
        else:
            if (after_blank and depth <= 0 and offset - start >= size and _BOUNDARY_HEADING_RE.match(line)):
                parts.append((source[start:offset], first_line))
                start, first_line = offset, number
            if _PLAIN_DEFINITION_RE.match(line):
                definitions.append(line)
            if "<" in line:
                comment = line.rfind("<!--") > line.rfind("-->")
                depth = max(0, depth + sum(-1 if tag[1] else 1 for tag in _RAW_BLOCK_TAG_RE.finditer(line)))
        after_blank = not line.strip()
        offset += len(line)
    parts.append((source[start:], first_line))
    return parts, "".join(definitions)


def _convert_with_python_markdown(
    source: str, prepare: Callable[[str], str], size: int, check: Check
) -> Iterator[ConvertedPiece]:
    import markdown

    converter = markdown.Markdown(extensions=["extra", "tables", "fenced_code", "toc", "sane_lists"])
    parts, definitions = [(source, 0)], ""
    if len(source) > size and not _found(_PYTHON_MARKDOWN_WHOLE_RE, source, check):
        parts, definitions = _split_plainly(source, size, check)
    if len(parts) > 1:
        anchors = AnchorAllocator()
        slugify = converter.treeprocessors["toc"].slugify
        converter.treeprocessors["toc"].slugify = (
            lambda value, separator: anchors.allocate(slugify(value, separator)))
        converter.convert(definitions)  # the converter remembers them for every part
    consumed = 0
    for text, line in parts:
        check()
        rendered = converter.convert(prepare(text))
        consumed += len(text)
        yield ConvertedPiece(
            rendered + "\n", list(_flat_headings(getattr(converter, "toc_tokens", []))), line, consumed)


def _flat_headings(tokens: list[dict[str, Any]]) -> Iterator[Heading]:
    for token in tokens:
        yield Heading(int(token["level"]), html.unescape(token["name"]), token["id"])
        yield from _flat_headings(token.get("children", []))


def convert_in_pieces_with_fallback(
    source: str, prepare: Callable[[str], str], *, size: int = PIECE_CHARS, check: Check = _no_check
) -> Iterator[ConvertedPiece]:
    """Convert *source* with Python-Markdown, then as plain text if that is missing too.

    *prepare* rewrites the GFM syntax Python-Markdown does not know.
    """
    try:
        yield from _convert_with_python_markdown(source, prepare, size, check)
    except ImportError:
        yield ConvertedPiece(f"<pre>{html.escape(source)}</pre>", [], 0, len(source))


def convert_with_fallback(source: str, prepare: Callable[[str], str]) -> ConvertedMarkdown:
    """Like :func:`convert_in_pieces_with_fallback`, in one go."""
    (piece,) = convert_in_pieces_with_fallback(source, prepare, size=max(1, len(source)))
    return ConvertedMarkdown(piece.html.removesuffix("\n"), piece.headings)
