"""Read FictionBook (``.fb2``) files with ``defusedxml``, as chapters for the book reader. Qt-free."""
from __future__ import annotations

import os
from html import escape
from typing import Any, Iterator, Optional
from urllib.parse import quote

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from atbcmder.core.i18n import tr

from .epub_book import EpubBook, EpubError, TocLink, TocNode
from .memory_book import MemoryItem, add_chapter, set_metadata, toc_entry

MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_DEPTH = 32
_HREF = "{http://www.w3.org/1999/xlink}href"
#: FictionBook elements and the HTML for them.
_TAGS = {
    "p": "p", "v": "div", "subtitle": "h4", "text-author": "p", "date": "p", "emphasis": "em", "strong": "strong",
    "strikethrough": "s", "sub": "sub", "sup": "sup", "code": "code", "cite": "blockquote", "epigraph": "blockquote",
    "annotation": "blockquote", "poem": "blockquote", "stanza": "p", "table": "table", "tr": "tr", "td": "td",
    "th": "th", "section": "div", "style": "span",
}


def _name(element: Any) -> str:
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def _find(parent: Any, *path: str) -> Any:
    for name in path:
        parent = next((child for child in parent if _name(child) == name), None) if parent is not None else None
    return parent


def _all(parent: Any, name: str) -> Iterator[Any]:
    return (child for child in (parent if parent is not None else ()) if _name(child) == name)


def _text(element: Any) -> str:
    return " ".join(" ".join(element.itertext()).split()) if element is not None else ""


def _link(element: Any) -> str:
    """The target of a link; files in circulation differ in its namespace."""
    return element.get(_HREF) or next(
        (value for name, value in element.attrib.items() if name.rpartition("}")[2] == "href"), "")


class _Converter:
    """Makes one chapter of each section that has text, and one of every other body."""

    def __init__(self, root: Any) -> None:
        self.root = root
        self.book = EpubBook()
        self.pictures = {
            item.get("id", ""): item for item in _all(root, "binary") if (item.get("content-type") or "").startswith("image/")}
        self._chapter_of: dict[str, str] = {}
        self._pages: list[tuple[str, list[Any], str]] = []

    def convert(self, fallback_title: str) -> EpubBook:
        self._read_description()
        for number, body in enumerate(_all(self.root, "body")):
            if number == 0:
                heading = [child for child in body if _name(child) != "section"]
                self.book.toc = self._split(list(_all(body, "section")), heading, 0)
            else:
                title = _text(_find(body, "title")) or body.get("name", "")
                self.book.toc.append(TocLink(title, self._add_page([body], title)))
        if not self._pages:
            raise EpubError(tr("The file is damaged or incomplete."))
        for name, elements, title in self._pages:
            add_chapter(self.book, name, "".join(self._html(element, 0) for element in elements), title)
        for name, picture in self.pictures.items():
            self.book.add_item(MemoryItem(
                f"images/{name}", "".join((picture.text or "").split()), picture.get("content-type", "")))
        if not self.book.get_metadata("DC", "title"):
            set_metadata(self.book, title=fallback_title)
        return self.book

    def _read_description(self) -> None:
        info = _find(self.root, "description", "title-info")
        publisher = _find(self.root, "description", "publish-info")
        names = [
            " ".join(filter(None, (_text(_find(author, part)) for part in ("first-name", "middle-name", "last-name"))))
            or _text(_find(author, "nickname")) for author in _all(info, "author")]
        set_metadata(
            self.book, title=_text(_find(info, "book-title")), creator=names, language=_text(_find(info, "lang")),
            date=_text(_find(publisher, "year")) or _text(_find(info, "date")),
            publisher=_text(_find(publisher, "publisher")), identifier=_text(_find(publisher, "isbn")),
            description=_text(_find(info, "annotation")))
        cover = _find(info, "coverpage", "image")
        if cover is not None and (name := _link(cover).lstrip("#")) in self.pictures:
            self.book.metadata[("OPF", "cover")] = [("", {"content": f"images/{name}"})]
            self._add_page([cover], "")

    def _add_page(self, elements: list[Any], title: str) -> str:
        name = f"chapter-{len(self._pages) + 1}.xhtml"
        self._pages.append((name, elements, title))
        for element in elements:
            for part in element.iter():
                if anchor := part.get("id"):
                    self._chapter_of.setdefault(anchor, name)
        return name

    def _split(self, sections: list[Any], heading: list[Any], depth: int) -> list[TocNode]:
        """Chapters for *sections*; *heading* is what precedes the first one in its parent."""
        nodes: list[TocNode] = []
        for section in sections:
            title = _text(_find(section, "title"))
            inner = list(_all(section, "section"))
            if not inner or depth >= MAX_DEPTH:
                name = self._add_page([*heading, section], title)
                nodes.append(TocLink(title or str(len(self._pages)), name))
            else:
                first = f"chapter-{len(self._pages) + 1}.xhtml"
                if anchor := section.get("id"):
                    self._chapter_of.setdefault(anchor, first)
                own = [child for child in section if _name(child) != "section"]
                children = self._split(inner, [*heading, *own], depth + 1)
                nodes.append(toc_entry(TocLink(title or str(len(self._pages)), first), children))
            heading = []
        return nodes

    def _html(self, element: Any, depth: int) -> str:
        """The HTML of *element*, with its text escaped; unknown elements leave only their text."""
        name = _name(element)
        if name == "image":
            source = quote("images/" + _link(element).lstrip("#"))
            return f'<p align="center"><img src="{source}" alt="{escape(element.get("alt") or "")}"/></p>'
        if name == "empty-line":
            return "<br/>"
        if depth > 200:
            return escape(_text(element))
        parts = [escape(element.text or "")]
        for child in element:
            parts.append(self._html(child, depth + 1))
            parts.append(escape(child.tail or ""))
        inner = "".join(parts)
        anchor = f' id="{escape(element.get("id"))}"' if element.get("id") else ""
        if name == "title":
            return f"<h2{anchor}>{inner.replace('<p>', '').replace('</p>', '<br/>')}</h2>"
        if name == "a":
            return f'<a href="{escape(self._target(_link(element)))}">{inner}</a>'
        tag = _TAGS.get(name)
        if tag is None:
            return inner
        if tag in ("td", "th"):
            for span in ("colspan", "rowspan"):
                if (element.get(span) or "").isdecimal():
                    anchor += f' {span}="{element.get(span)}"'
        return f"<{tag}{anchor}>{inner}</{tag}>"

    def _target(self, link: str) -> str:
        if not link.startswith("#"):
            return link
        return self._chapter_of.get(link[1:], "") + "#" + quote(link[1:])


def _parse(filepath: str) -> Optional[Any]:
    try:
        return ElementTree.parse(filepath).getroot()
    except (ElementTree.ParseError, DefusedXmlException, ValueError, LookupError):
        return None


def read_fb2(filepath: str) -> EpubBook:
    """The book at *filepath*; raises :class:`EpubError` for files that are not FictionBook."""
    if os.path.getsize(filepath) > MAX_FILE_BYTES:
        raise EpubError(tr("This file is too large to preview."))
    root = _parse(filepath)
    if root is None or _name(root) != "FictionBook":
        raise EpubError(tr("The file is damaged or incomplete."))
    return _Converter(root).convert(os.path.basename(filepath))
