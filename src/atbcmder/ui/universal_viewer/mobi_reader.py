"""Kindle books (``.mobi``, ``.azw3``) through the optional package ``mobi``. Qt-free.

This module is the only place that knows the package, which is licensed under the GPL and
therefore neither a dependency nor part of the releases. It unpacks a book into a temporary
folder, as an EPUB file or as one long page; the folder is deleted together with the book.
"""
from __future__ import annotations

import glob
import mimetypes
import os
import posixpath
import re
import shutil
import weakref

from defusedxml import ElementTree

from atbcmder.core.i18n import tr
from atbcmder.core.vfs_temp import make_archive_temp_dir

from . import epub_book as epub
from .memory_book import XHTML, MemoryItem, set_metadata
from .optional_package import require

_PAGE_BREAK = re.compile(rb"<mbp:pagebreak[^>]*>(?:\s*</mbp:pagebreak>)?", re.IGNORECASE)
_ANCHOR = re.compile(rb"""<[^>]+\b(?:id|name)\s*=\s*["']([^"']+)["']""")
_LOCAL_LINK = re.compile(rb"""(\bhref\s*=\s*["'])#([^"']+)""")


def read_mobi(filepath: str) -> epub.EpubBook:
    """The book at *filepath*; raises :class:`epub_book.EpubError` if it cannot be shown."""
    unpack = require("mobi.kindleunpack", "mobi").unpackBook
    require("loguru").logger.disable("mobi")  # it reports every step on the console
    folder = make_archive_temp_dir()
    try:
        unpack(filepath, folder, epubver="A")
        page = os.path.join(folder, "mobi7", "book.html")
        if unpacked := glob.glob(os.path.join(glob.escape(folder), "mobi8", "*.epub")):
            book = epub.read_epub(unpacked[0])
        elif os.path.exists(page):
            book = _read_page(page)
        else:
            raise epub.EpubError(tr("The file is damaged or incomplete."))
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        if "encrypted" in str(exc).lower() or "drm" in type(exc).__name__.lower():
            raise epub.EpubError(tr("This book is copy-protected and cannot be shown.")) from exc
        if isinstance(exc, (epub.EpubError, OSError)):
            raise
        raise epub.EpubError(tr("The file is damaged or incomplete.")) from exc
    weakref.finalize(book, shutil.rmtree, folder, ignore_errors=True)
    if not book.get_metadata("DC", "title"):
        set_metadata(book, title=os.path.basename(filepath))
    return book


def _read_page(path: str) -> epub.EpubBook:
    """Split the page of an old Kindle book at its page breaks."""
    folder = os.path.dirname(path)
    with open(path, "rb") as stream:
        data = epub.chapter_bytes_as_utf8(stream.read(epub.MAX_MEMBER_BYTES))
    _head, separator, body = data.partition(b"<body")
    body = body.partition(b">")[2] if separator else data
    chapters = [part for part in _PAGE_BREAK.split(body) if part.strip()]
    chapter_of = {
        anchor: number for number in range(len(chapters), 0, -1) for anchor in _ANCHOR.findall(chapters[number - 1])}

    def redirect(match: re.Match[bytes]) -> bytes:
        return b"%schapter-%d.xhtml#%s" % (match[1], chapter_of.get(match[2], 1), match[2])

    book = epub.EpubBook()
    for number, chapter in enumerate(chapters, 1):
        name = f"chapter-{number}.xhtml"
        page = b"<html><body>" + _LOCAL_LINK.sub(redirect, chapter) + b"</body></html>"
        book.add_item(MemoryItem(name, page, XHTML))
        book.spine.append((name, True))
    for picture in glob.glob(os.path.join(glob.escape(folder), "Images", "*")):
        with open(picture, "rb") as stream:
            name = "Images/" + os.path.basename(picture)
            book.add_item(MemoryItem(name, stream.read(), mimetypes.guess_type(picture)[0] or ""))
    _read_sidecars(folder, book, {anchor.decode("utf-8", "replace"): n for anchor, n in chapter_of.items()})
    if not book.toc:
        book.toc = [epub.TocLink(str(number), f"chapter-{number}.xhtml") for number in range(1, len(chapters) + 1)]
    return book


def _read_sidecars(folder: str, book: epub.EpubBook, chapter_of: dict[str, int]) -> None:
    """Title, author and contents from the files written next to the page."""
    for path in (os.path.join(folder, "content.opf"), os.path.join(folder, "toc.ncx")):
        try:
            root = ElementTree.parse(path).getroot()
        except (OSError, ElementTree.ParseError, ValueError):
            continue  # both are optional
        for element in root.iter():
            name = posixpath.basename(str(element.tag).replace("}", "/")).lower()
            if "purl.org/dc/" in str(element.tag) and (text := " ".join("".join(element.itertext()).split())):
                book.metadata.setdefault(("DC", name), []).append((text, {}))
            elif name == "navpoint":
                label = next((e for e in element.iter() if str(e.tag).endswith("navLabel")), None)
                target = next((e.get("src", "") for e in element.iter() if str(e.tag).endswith("content")), "")
                anchor = target.partition("#")[2]
                title = " ".join("".join(label.itertext()).split()) if label is not None else ""
                book.toc.append(epub.TocLink(title, f"chapter-{chapter_of.get(anchor, 1)}.xhtml#{anchor}"))
