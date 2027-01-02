"""Allowlist HTML sanitizer for untrusted documents rendered in QTextBrowser.

Markdown files, e-mail bodies and notebook outputs carry author-controlled
HTML.  ``sanitize_html`` rebuilds that markup from an allowlist:

* ``<script>``, ``<style>``, ``<iframe>``, ``<object>``, ``<embed>``, ``<form>``
  and similar elements are dropped together with their content;
* event-handler attributes (``on*``) and anything outside the per-tag
  attribute allowlist are removed;
* URL attributes only keep ``http``/``https``/``mailto``/``cid``/``#anchor``
  and relative references; ``javascript:``/``vbscript:``/``file:`` and other
  schemes are stripped, and ``data:`` URIs survive only as strictly validated
  ``data:image/(png|jpeg|gif|webp);base64`` images;
* ``style`` attributes lose declarations that could load resources or break
  out of the document (``url(``, ``expression(``, ``@import``, ``position``).

Every surviving attribute value is re-escaped, so a crafted value can never
break out of its attribute.
"""
from __future__ import annotations

import base64
import binascii
import html
import re
from html.parser import HTMLParser

#: Elements removed together with everything inside them.
_DROP_WITH_CONTENT = frozenset({
    "script", "style", "iframe", "frame", "frameset", "object", "embed", "applet",
    "form", "noscript", "template", "title", "head", "meta", "link", "base",
    "svg", "math", "audio", "video", "canvas", "select", "textarea", "button",
})

_ALLOWED_TAGS = frozenset({
    "a", "abbr", "b", "blockquote", "br", "caption", "cite", "code", "col",
    "colgroup", "dd", "del", "details", "dfn", "div", "dl", "dt", "em", "figcaption",
    "figure", "font", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "ins",
    "kbd", "li", "mark", "ol", "p", "pre", "q", "s", "samp", "small", "span",
    "strike", "strong", "sub", "summary", "sup", "table", "tbody", "td", "tfoot",
    "th", "thead", "tr", "tt", "u", "ul", "var", "center", "body", "html", "input",
})

_VOID_TAGS = frozenset({"br", "hr", "img", "col", "input"})

_GLOBAL_ATTRS = frozenset({"class", "id", "title", "style", "align", "dir", "lang"})
_TAG_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "name"}),
    "img": frozenset({"src", "alt", "width", "height"}),
    "td": frozenset({"colspan", "rowspan", "valign", "width", "bgcolor"}),
    "th": frozenset({"colspan", "rowspan", "valign", "width", "bgcolor"}),
    "table": frozenset({"border", "cellpadding", "cellspacing", "width", "bgcolor"}),
    "col": frozenset({"span", "width"}),
    "colgroup": frozenset({"span", "width"}),
    "ol": frozenset({"start", "type"}),
    "ul": frozenset({"type"}),
    "li": frozenset({"value"}),
    "font": frozenset({"color", "face", "size"}),
    "input": frozenset({"type", "checked", "disabled"}),
    "details": frozenset({"open"}),
}
_URL_ATTRS = frozenset({"href", "src"})

_SAFE_SCHEMES = frozenset({"http", "https", "mailto", "cid"})
_DATA_IMAGE_RE = re.compile(
    r"^data:image/(png|jpeg|jpg|gif|webp);base64,([A-Za-z0-9+/\s]*={0,2})$", re.IGNORECASE)
_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x20\x7f]+")
_UNSAFE_STYLE_RE = re.compile(
    r"url\s*\(|expression\s*\(|@import|javascript:|vbscript:|behavior\s*:|-moz-binding|position\s*:",
    re.IGNORECASE,
)

#: Largest base64 payload kept for an inline image (≈ 12 MB decoded).
MAX_DATA_IMAGE_CHARS = 16 * 1024 * 1024


def safe_data_image_uri(mime_subtype: str, payload: str) -> str | None:
    """Return a canonical ``data:image/...;base64,`` URI, or None if *payload* is not clean base64."""
    subtype = mime_subtype.lower()
    if subtype == "jpg":
        subtype = "jpeg"
    if subtype not in {"png", "jpeg", "gif", "webp"}:
        return None
    compact = "".join(payload.split())
    if not compact or len(compact) > MAX_DATA_IMAGE_CHARS:
        return None
    try:
        base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        return None
    return f"data:image/{subtype};base64,{compact}"


def sanitize_url(value: str, attr: str = "href") -> str | None:
    """Return *value* when it is a safe link/image reference, else None."""
    stripped = value.strip()
    probe = _CONTROL_CHARS_RE.sub("", stripped)
    if not probe:
        return None
    if probe.lower().startswith("data:"):
        if attr != "src":
            return None
        match = _DATA_IMAGE_RE.match(stripped)
        if not match:
            return None
        return safe_data_image_uri(match.group(1), match.group(2))
    scheme_match = _SCHEME_RE.match(probe)
    if scheme_match is None:
        return stripped  # Relative reference or #anchor.
    scheme = scheme_match.group(1).lower()
    if scheme in _SAFE_SCHEMES:
        return stripped
    return None


def sanitize_style(value: str) -> str | None:
    """Drop declarations that load resources or reposition content."""
    kept = [decl for decl in value.split(";") if decl.strip() and not _UNSAFE_STYLE_RE.search(decl)]
    return "; ".join(d.strip() for d in kept) or None


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._drop_depth = 0
        self._drop_tag: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, self_closing=True)

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], *, self_closing: bool) -> None:
        tag = tag.lower()
        if self._drop_depth:
            if tag == self._drop_tag[-1] and not self_closing and tag not in _VOID_TAGS:
                self._drop_depth += 1
            return
        if tag in _DROP_WITH_CONTENT:
            if not self_closing and tag not in _VOID_TAGS:
                self._drop_depth = 1
                self._drop_tag.append(tag)
            return
        if tag not in _ALLOWED_TAGS:
            return  # Unknown wrapper: keep its text, drop the tag.
        if tag == "input" and (dict(attrs).get("type") or "").lower() != "checkbox":
            return  # Only GFM task-list checkboxes survive.

        allowed = _GLOBAL_ATTRS | _TAG_ATTRS.get(tag, frozenset())
        parts = [tag]
        for name, raw in attrs:
            name = name.lower()
            if name.startswith("on") or name not in allowed:
                continue
            value = "" if raw is None else raw
            if name in _URL_ATTRS:
                safe = sanitize_url(value, name)
                if safe is None:
                    continue
                value = safe
            elif name == "style":
                safe = sanitize_style(value)
                if safe is None:
                    continue
                value = safe
            parts.append(f'{name}="{html.escape(value, quote=True)}"')
        if tag == "input":
            if not any(part.startswith("disabled=") for part in parts[1:]):
                parts.append('disabled="disabled"')
        self.out.append("<" + " ".join(parts) + (" />" if tag in _VOID_TAGS else ">"))

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._drop_depth:
            if tag == self._drop_tag[-1]:
                self._drop_depth -= 1
                if self._drop_depth == 0:
                    self._drop_tag.pop()
            return
        if tag in _ALLOWED_TAGS and tag not in _VOID_TAGS:
            self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self._drop_depth:
            self.out.append(html.escape(data, quote=False))

    def handle_comment(self, data: str) -> None:
        return  # Comments can hide conditional markup; never emit them.

    def handle_decl(self, decl: str) -> None:
        return

    def handle_pi(self, data: str) -> None:
        return

    def unknown_decl(self, data: str) -> None:
        return


class HtmlSanitizer:
    """Sanitizes markup that arrives in pieces, as if they had been joined first.

    An element that is dropped with its content stays dropped across pieces.
    """

    def __init__(self) -> None:
        self._parser = _Sanitizer()

    def feed(self, markup: str) -> str:
        """The sanitized markup that is certain so far; trailing text may follow later."""
        self._parser.feed(markup)
        return self._take()

    def finish(self) -> str:
        self._parser.close()
        return self._take()

    def _take(self) -> str:
        ready = "".join(self._parser.out)
        self._parser.out.clear()
        return ready


def sanitize_html(markup: str) -> str:
    """Return *markup* rebuilt from the allowlist (see module docstring)."""
    if not markup:
        return ""
    sanitizer = HtmlSanitizer()
    return sanitizer.feed(markup) + sanitizer.finish()
