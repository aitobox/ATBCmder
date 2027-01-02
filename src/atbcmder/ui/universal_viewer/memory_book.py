"""Books that are converted to chapters in memory, for formats other than EPUB. Qt-free."""
from __future__ import annotations

import base64
import binascii
from html import escape
from typing import Optional

from .epub_book import EpubBook, EpubItem, TocNode

XHTML = "application/xhtml+xml"


class MemoryItem(EpubItem):
    """A chapter or picture whose content is already there, as bytes or as Base64 text."""

    def __init__(self, name: str, content: bytes | str, media_type: str = XHTML, title: str = "") -> None:
        self.id = self.file_name = name
        self.media_type = media_type
        self.properties = frozenset()
        self.title = title
        self._content = content

    @property
    def content_size(self) -> int:
        return len(self._content) if isinstance(self._content, bytes) else len(self._content) * 3 // 4

    def get_content(self) -> bytes:
        if isinstance(self._content, bytes):
            return self._content
        try:
            return base64.b64decode(self._content)
        except (binascii.Error, ValueError):  # a damaged picture is left out
            return b""


def add_chapter(book: EpubBook, name: str, body: str, title: str = "") -> None:
    """Append a chapter with the HTML *body* to the reading order."""
    page = f"<html><head><title>{escape(title)}</title></head><body>{body}</body></html>"
    book.add_item(MemoryItem(name, page.encode("utf-8", "replace"), title=title))
    book.spine.append((name, True))


def set_metadata(book: EpubBook, **fields: Optional[str] | list[str]) -> None:
    """Store Dublin Core *fields*; empty ones are left out."""
    for name, value in fields.items():
        values = [value] if isinstance(value, str) else value or []
        if values := [text for text in values if text]:
            book.metadata[("DC", name)] = [(text, {}) for text in values]


def toc_entry(link: TocNode, children: list[TocNode]) -> TocNode:
    return (link, children) if children and not isinstance(link, tuple) else link
