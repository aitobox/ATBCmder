"""reStructuredText as sanitized preview HTML, in the form the Markdown preview uses. Qt-free.

The file is only text to this module: directives that read other files, fetch addresses or
insert raw HTML are off, and so are docutils' own configuration files.
"""
from __future__ import annotations

import html
import re
from functools import lru_cache
from typing import Any, Callable

from .html_sanitizer import sanitize_html
from .latex_text import latex_to_html
from .markdown_blocks import render_callouts
from .markdown_engine import Heading, nest_headings
from .markdown_renderer import RenderedMarkdown, highlight_fenced_code_blocks
from .optional_package import MissingPackageError, require

RST_EXTENSIONS = frozenset({".rst"})

_SETTINGS: dict[str, Any] = {
    "_disable_config": True,  # a docutils.conf beside the file must not change these settings
    "file_insertion_enabled": False,
    "raw_enabled": False,
    "report_level": 5,
    "halt_level": 5,
    "warning_stream": False,
    "traceback": True,  # raise errors instead of ending the process
    "doctitle_xform": False,
    "syntax_highlight": "none",
    "embed_stylesheet": False,
    "stylesheet_path": None,
    "smart_quotes": False,
}
_CALLOUTS = {
    "note": "NOTE", "tip": "TIP", "hint": "TIP", "important": "IMPORTANT",
    "warning": "WARNING", "attention": "WARNING", "caution": "CAUTION", "danger": "CAUTION", "error": "CAUTION",
}
#: ``:role:`text``` and ``:role:`text <target>```, as documentation tools extend the format.
_ROLE_RE = re.compile(r":[\w:+.-]+:`~?(?P<text>.*?)(?:\s*<[^<>]*>)?`", re.DOTALL)


@lru_cache(maxsize=1)
def _writer_class() -> type:
    """A docutils writer for flat HTML: no section boxes, so long files can be shown in slices."""
    nodes = require("docutils.nodes", "docutils")
    html4css1 = require("docutils.writers.html4css1", "docutils")

    class Translator(html4css1.HTMLTranslator):  # type: ignore[misc, name-defined]
        def visit_section(self, _node: Any) -> None:
            self.section_level += 1

        def depart_section(self, _node: Any) -> None:
            self.section_level -= 1

        def visit_title(self, node: Any) -> None:
            if not isinstance(node.parent, nodes.section):
                super().visit_title(node)
                return
            level = min(self.section_level, 6)
            anchors = "".join(f'<a name="{html.escape(name)}"></a>' for name in node.parent["ids"][1:])
            self.body.append(f'<h{level} id="{html.escape(node.parent["ids"][0])}">{anchors}')
            self.context.append(f"</h{level}>\n")

        def visit_literal_block(self, node: Any) -> None:
            if any(not isinstance(child, nodes.Text) for child in node.children):
                super().visit_literal_block(node)  # has links or emphasis inside
                return
            language = next((name for name in node["classes"] if name != "code"), "")
            attribute = f' class="language-{html.escape(language)}"' if language else ""
            self.body.append(f"<pre><code{attribute}>{html.escape(node.astext())}</code></pre>\n")
            raise nodes.SkipNode

        def visit_math(self, node: Any, math_env: str = "") -> None:
            self.body.append(f'<span class="math">{latex_to_html(node.astext())}</span>')
            raise nodes.SkipNode

        def visit_math_block(self, node: Any, math_env: str = "") -> None:
            self.body.append(f'<p class="math-block" align="center">{latex_to_html(node.astext())}</p>\n')
            raise nodes.SkipNode

        def visit_admonition(self, node: Any, name: str = "") -> None:
            known = next((kind for kind in node["classes"] if kind in _CALLOUTS), "")
            title = ""
            if node.children and isinstance(node.children[0], nodes.title):
                own_title = node.children.pop(0).astext()  # an English word for the known kinds
                title = "" if known else html.escape(own_title)
            kind = _CALLOUTS.get(known, "NOTE")
            self.body.append(f"<blockquote><p>[!{kind}] {title}</p>\n")

        def depart_admonition(self, node: Any = None) -> None:
            self.body.append("</blockquote>\n")

    class Writer(html4css1.Writer):  # type: ignore[misc, name-defined]
        def __init__(self) -> None:
            super().__init__()
            self.translator_class = Translator

    return Writer


def _parser(check: Callable[[], None]) -> Any:
    rst = require("docutils.parsers.rst", "docutils")

    class Parser(rst.Parser):  # type: ignore[misc, name-defined]
        """Asks *check* now and then whether to go on."""

        def setup_parse(self, inputstring: str, document: Any) -> None:
            super().setup_parse(inputstring, document)
            note_source = document.note_source

            def note_and_check(source: Any, offset: Any) -> None:
                check()
                note_source(source, offset)

            document.note_source = note_and_check

    return Parser()


def _keep_unknown_markup(document: Any) -> None:
    """Show what only other tools understand as text, instead of leaving it out."""
    nodes = require("docutils.nodes", "docutils")
    for message in list(document.findall(nodes.system_message)):
        blocks = [child for child in message.children if isinstance(child, nodes.literal_block)]
        if message["level"] > 1 and blocks and message.parent is not None:
            message.parent.replace(message, blocks)
    for problem in list(document.findall(nodes.problematic)):
        role = _ROLE_RE.fullmatch(problem.astext())
        text = role["text"] if role is not None else problem.astext()
        problem.parent.replace(problem, nodes.literal(text, text) if role is not None else nodes.Text(text))


def _headings(document: Any) -> list[Heading]:
    nodes = require("docutils.nodes", "docutils")
    headings = []
    for section in document.findall(nodes.section):
        level, parent = 1, section.parent
        while isinstance(parent, nodes.section):
            level, parent = level + 1, parent.parent
        title = section.next_node(nodes.title)
        if title is not None:
            # docutils notes the line of the underline.
            line = (title.line or section.line or 0) - 1
            headings.append(Heading(level, title.astext(), section["ids"][0], line if line > 0 else None))
    return headings


def _convert(source: str, check: Callable[[], None]) -> tuple[str, list[Heading]]:
    core = require("docutils.core", "docutils")
    document = core.publish_doctree(source, parser=_parser(check), settings_overrides=_SETTINGS)
    _keep_unknown_markup(document)
    headings = _headings(document)
    check()
    writer = _writer_class()()
    core.publish_from_doctree(document, writer=writer, settings_overrides=_SETTINGS)
    check()
    return writer.parts["docinfo"] + writer.parts["fragment"], headings


def render_rst(source: str, *, is_dark: bool, check: Callable[[], None] = lambda: None) -> RenderedMarkdown:
    """Render *source*; without docutils, or when it gives up, the preview shows the text itself."""
    try:
        body, headings = _convert(source, check)
    except (MissingPackageError, RecursionError) as exc:
        return RenderedMarkdown(body_html=(
            f"<p><em>{html.escape(str(exc))}</em></p>\n<pre>{html.escape(source)}</pre>"))
    safe_body = highlight_fenced_code_blocks(sanitize_html(render_callouts(body)), is_dark=is_dark)
    return RenderedMarkdown(body_html=safe_body, toc_tokens=nest_headings(headings))
