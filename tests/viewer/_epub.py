"""Write small EPUB files for the reader tests."""
from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape, quoteattr

CONTAINER = (
    '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
    '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def chapter_xhtml(title: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
        f"<head><title>{escape(title)}</title></head><body>{body}</body></html>"
    )


def write_epub(
    path: Path,
    *,
    title: str = "Book",
    chapters: list[tuple[str, str, str]],
    toc: Optional[list[tuple[str, str]]] = None,
    extra: Optional[dict[str, tuple[str, bytes]]] = None,
    metadata: str = "",
    nav: Optional[str] = None,
    ncx: Optional[str] = None,
    raw: Optional[dict[str, bytes]] = None,
) -> None:
    """Write a book of ``(title, file name, body)`` chapters.

    *toc* becomes an NCX; *nav* and *ncx* replace the body of the EPUB 3 or EPUB 2
    navigation document.  *extra* adds manifest items, *raw* adds or replaces
    members of the archive as they are.
    """
    members: dict[str, bytes] = {"META-INF/container.xml": CONTAINER.encode()}
    manifest = []
    for index, (chapter_title, name, body) in enumerate(chapters):
        manifest.append((f"c{index}", name, "application/xhtml+xml", ""))
        members[f"OEBPS/{name}"] = chapter_xhtml(chapter_title, body).encode()
    for index, (name, (media_type, data)) in enumerate((extra or {}).items()):
        manifest.append((f"x{index}", name, media_type, ""))
        members[f"OEBPS/{name}"] = data
    if toc is not None and ncx is None:
        ncx = "".join(
            f"<navPoint><navLabel><text>{escape(label)}</text></navLabel><content src={quoteattr(href)}/></navPoint>"
            for label, href in toc
        )
    if ncx is not None:
        manifest.append(("ncx", "toc.ncx", "application/x-dtbncx+xml", ""))
        members["OEBPS/toc.ncx"] = (
            '<?xml version="1.0"?><!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" '
            '"http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">'
            f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{ncx}</navMap></ncx>'
        ).encode()
    if nav is not None:
        manifest.append(("nav", "nav/nav.xhtml", "application/xhtml+xml", "nav"))
        members["OEBPS/nav/nav.xhtml"] = nav.encode()
    items = "".join(
        f'<item id="{i}" href={quoteattr(h)} media-type="{m}"' + (f' properties="{p}"' if p else "") + "/>"
        for i, h, m, p in manifest
    )
    refs = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    members["OEBPS/content.opf"] = (
        '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{escape(title)}</dc:title>{metadata}</metadata>"
        f'<manifest>{items}</manifest><spine toc="ncx">{refs}</spine></package>'
    ).encode()
    members.update(raw or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        for name, data in members.items():
            archive.writestr(name, data)
