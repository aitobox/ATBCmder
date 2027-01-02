"""Blocks that GitHub adds to Markdown: callouts, and captions for diagrams.

Both work on the HTML a Markdown engine produced, before it is sanitized, so they
behave the same whichever engine was used.
"""
from __future__ import annotations

import html
import re
from typing import Optional

from atbcmder.core.i18n import tr

_QUOTE_TAG_RE = re.compile(r"<(/?)blockquote\b[^>]*>")
_OPEN_QUOTE_AT_END_RE = re.compile(r"<blockquote\b[^>]*>\s*\Z")
_MARKER_RE = re.compile(
    r"\s*<p>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*(?P<title>[^\n<]*)(?:<br\s*/?>)?\s*(?P<end></p>)?",
    re.IGNORECASE,
)
_DIAGRAM_RE = re.compile(r'<pre><code class="language-(mermaid|plantuml|dot|graphviz)">', re.IGNORECASE)
_DIAGRAM_NAMES = {"mermaid": "Mermaid", "plantuml": "PlantUML", "dot": "Graphviz", "graphviz": "Graphviz"}

CALLOUT_ICONS = {"note": "ℹ️", "tip": "💡", "important": "📌", "warning": "⚠️", "caution": "🛑"}


def _callout_title(kind: str) -> str:
    return {
        "note": tr("Note"), "tip": tr("Tip"), "important": tr("Important"),
        "warning": tr("Warning"), "caution": tr("Caution"),
    }[kind]


class CalloutRenderer:
    """Turns block quotes that start with ``[!NOTE]`` and its siblings into callouts.

    The result is a two-column table, because that is how ``QTextBrowser`` can draw
    a coloured bar beside a block. A document may be fed in pieces.
    """

    def __init__(self) -> None:
        #: For every open block quote, whether it is a callout.
        self._stack: list[bool] = []
        #: An opening tag at the end of a piece; what follows it decides what it becomes.
        self._pending = ""

    def feed(self, body: str) -> str:
        body, self._pending = self._pending + body, ""
        unfinished = _OPEN_QUOTE_AT_END_RE.search(body, max(0, len(body) - 1024))
        if unfinished is not None:
            body, self._pending = body[:unfinished.start()], unfinished.group(0)
        return self._render(body)

    def finish(self) -> str:
        body, self._pending = self._pending, ""
        return self._render(body)

    def _render(self, body: str) -> str:
        if "[!" not in body and True not in self._stack:
            return body
        out: list[str] = []
        position = 0
        for tag in _QUOTE_TAG_RE.finditer(body):
            if tag.start() < position:
                continue
            out.append(body[position:tag.start()])
            position = tag.end()
            if tag.group(1):
                is_callout = self._stack.pop() if self._stack else False
                out.append("</td></tr></table>" if is_callout else tag.group(0))
                continue
            marker = _MARKER_RE.match(body, position)
            self._stack.append(marker is not None)
            if marker is None:
                out.append(tag.group(0))
                continue
            kind = marker.group(1).lower()
            title = marker.group("title").strip() or html.escape(_callout_title(kind))
            out.append(
                f'<table class="callout callout-{kind}" width="100%" cellspacing="0"><tr>'
                f'<td class="callout-bar" width="4"></td><td class="callout-body">'
                f'<p class="callout-title">{CALLOUT_ICONS[kind]} {title}</p>'
            )
            if marker.group("end") is None:
                out.append("<p>")
            position = marker.end()
        out.append(body[position:])
        return "".join(out)


def render_callouts(body: str) -> str:
    """The whole *body* with its callouts; see :class:`CalloutRenderer`."""
    renderer = CalloutRenderer()
    return renderer.feed(body) + renderer.finish()


def caption_diagrams(body: str) -> str:
    """Name the language above a diagram that can only be shown as its source."""
    def caption(match: re.Match[str]) -> str:
        name = _DIAGRAM_NAMES[match.group(1).lower()]
        return f'<p class="block-caption">{name}</p>{match.group(0)}'

    return _DIAGRAM_RE.sub(caption, body)


def callout_css(is_dark: bool) -> str:
    """Style sheet of the callouts, in the colours GitHub uses."""
    palette: dict[str, tuple[str, Optional[str]]] = {
        "note": ("#4493f8", "#1b2a41") if is_dark else ("#0969da", "#eef6ff"),
        "tip": ("#3fb950", "#1a2f22") if is_dark else ("#1a7f37", "#effbf2"),
        "important": ("#ab7df8", "#291f3d") if is_dark else ("#8250df", "#f8f2ff"),
        "warning": ("#d29922", "#33290f") if is_dark else ("#9a6700", "#fff8e5"),
        "caution": ("#f85149", "#3b1d1e") if is_dark else ("#cf222e", "#fff1f0"),
    }
    rules = [
        ".callout { margin-top: 8px; margin-bottom: 16px; }",
        ".callout td { border: 0; }",
        ".callout-bar { padding: 0; }",
        ".callout-body { padding: 8px 14px; }",
        ".callout-title { font-weight: 600; margin-bottom: 6px; }",
    ]
    for kind, (accent, fill) in palette.items():
        rules.append(f".callout-{kind} .callout-bar {{ background-color: {accent}; }}")
        rules.append(f".callout-{kind} .callout-body {{ background-color: {fill}; }}")
        rules.append(f".callout-{kind} .callout-title {{ color: {accent}; }}")
    return "\n".join(rules)
