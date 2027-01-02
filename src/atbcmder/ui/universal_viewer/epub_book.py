"""Read EPUB 2 and EPUB 3 books with the standard library and ``defusedxml``.

The reader needs four things from a book: its metadata, the reading order, the
table of contents and the bytes of single members.  Only the package document
and the navigation document are parsed when a book opens; everything else is
read on demand.

Nothing is ever extracted to disk.  Member names are looked up in the archive's
own directory, so a name such as ``../../etc/passwd`` can only miss.  No file
handle stays open between reads, and :meth:`EpubItem.get_content` may be called
from any thread.
"""
from __future__ import annotations

import posixpath
import re
import struct
import zipfile
import zlib
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Iterator, Optional, Union
from urllib.parse import quote, unquote

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from atbcmder.core.i18n import tr

from .epub_scheme import resolve_epub_href

#: Package, navigation and container documents larger than this are refused.
MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
#: Largest chapter, image or font that is unpacked into memory.
MAX_MEMBER_BYTES = 256 * 1024 * 1024
#: Deepest table of contents that is shown.
MAX_TOC_DEPTH = 32

CONTAINER_PATH = "META-INF/container.xml"
ENCRYPTION_PATH = "META-INF/encryption.xml"
NCX_MEDIA_TYPE = "application/x-dtbncx+xml"
#: Font obfuscation is listed as encryption but does not protect any text.
_FONT_OBFUSCATION = frozenset({
    "http://www.idpf.org/2008/embedding",
    "http://ns.adobe.com/pdf/enc#RC",
})
_LOCAL_HEADER = struct.Struct("<4s5H3I2H")
_ENCODING_RE = re.compile(rb"""^\s*<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")
_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?([A-Za-z0-9._-]+)""", re.IGNORECASE)

Metadata = list[tuple[str, dict[str, str]]]


class EpubError(ValueError):
    """The file is not a readable EPUB; the message is meant for the user."""


@dataclass(frozen=True)
class TocLink:
    """One entry of the table of contents; *href* is a quoted archive path."""

    title: str
    href: str


TocNode = Union[TocLink, tuple[TocLink, list[Any]]]


class EpubArchive:
    """The members of the ZIP container, read one at a time."""

    def __init__(self, filepath: str) -> None:
        self.filepath = filepath
        try:
            with zipfile.ZipFile(filepath) as archive:
                infos = archive.infolist()
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, ValueError) as exc:
            raise EpubError(tr("This is not a valid EPUB file.")) from exc
        self._infos = {info.filename: info for info in infos if not info.is_dir()}
        self._folded = {unquote(name).casefold(): name for name in reversed(list(self._infos))}

    def __iter__(self) -> Iterator[str]:
        return iter(self._infos)

    def find(self, path: str) -> Optional[str]:
        """The member for *path*, allowing for escapes and letter case that differ."""
        if path in self._infos:
            return path
        return self._folded.get(unquote(path).casefold())

    def size(self, name: str) -> int:
        info = self._infos.get(name)
        return info.file_size if info is not None else 0

    def read(self, name: str, limit: int = MAX_MEMBER_BYTES) -> bytes:
        """Unpack the member *name*; raises :class:`EpubError` when it cannot be read."""
        info = self._infos.get(name)
        if info is None:
            raise EpubError(tr("File not found: {path}").format(path=name))
        if info.file_size > limit or info.compress_size > limit:
            raise EpubError(tr("This file is too large to preview."))
        if info.flag_bits & 0x1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise EpubError(tr("This is not a valid EPUB file."))
        with open(self.filepath, "rb") as stream:
            stream.seek(info.header_offset)
            header = stream.read(_LOCAL_HEADER.size)
            if len(header) != _LOCAL_HEADER.size or header[:4] != b"PK\x03\x04":
                raise EpubError(tr("This is not a valid EPUB file."))
            fields = _LOCAL_HEADER.unpack(header)
            stream.seek(fields[9] + fields[10], 1)
            packed = stream.read(info.compress_size)
        if info.compress_type == zipfile.ZIP_STORED:
            return packed
        try:
            # The size in the directory may lie, so the limit holds here as well.
            unpacker = zlib.decompressobj(-zlib.MAX_WBITS)
            data = unpacker.decompress(packed, limit + 1)
        except zlib.error as exc:
            raise EpubError(tr("This is not a valid EPUB file.")) from exc
        if len(data) > limit:
            raise EpubError(tr("This file is too large to preview."))
        return data


class EpubItem:
    """One manifest entry; its content is read each time it is asked for."""

    def __init__(
        self, archive: EpubArchive, item_id: str, file_name: str, media_type: str, properties: str = "",
    ) -> None:
        self._archive = archive
        self.id = item_id
        self.file_name = file_name
        self.media_type = media_type
        self.properties = frozenset(properties.split())
        self.title = ""

    @property
    def content_size(self) -> int:
        """Unpacked size in bytes, known without reading the content."""
        return self._archive.size(self.file_name)

    def get_content(self) -> bytes:
        return self._archive.read(self.file_name)


@dataclass
class EpubBook:
    """A parsed package document: metadata, manifest, reading order and contents."""

    items: list[EpubItem] = field(default_factory=list)
    spine: list[tuple[str, bool]] = field(default_factory=list)
    toc: list[TocNode] = field(default_factory=list)
    metadata: dict[tuple[str, str], Metadata] = field(default_factory=dict)
    _by_id: dict[str, EpubItem] = field(default_factory=dict)
    _by_path: dict[str, EpubItem] = field(default_factory=dict)

    def add_item(self, item: EpubItem) -> None:
        self.items.append(item)
        self._by_id.setdefault(item.id, item)
        self._by_path.setdefault(unquote(item.file_name), item)

    def get_metadata(self, namespace: str, name: str) -> Metadata:
        return self.metadata.get((namespace, name), [])

    def get_items(self) -> list[EpubItem]:
        return self.items

    def get_item_with_id(self, item_id: str) -> Optional[EpubItem]:
        return self._by_id.get(item_id)

    def get_item_with_href(self, path: str) -> Optional[EpubItem]:
        return self._by_path.get(unquote(path))


def read_epub(filepath: str) -> EpubBook:
    """Parse the book at *filepath*; raises :class:`EpubError` or :class:`OSError`."""
    archive = EpubArchive(filepath)
    package_path = _package_path(archive)
    package = _parse_xml(archive.read(package_path, MAX_DOCUMENT_BYTES))
    if package is None:
        raise EpubError(tr("This is not a valid EPUB file."))

    book = EpubBook()
    _read_metadata(package, book)
    _read_manifest(package, package_path, archive, book)
    spine = _child(package, "spine")
    for ref in _children(spine, "itemref"):
        item_id = ref.get("idref", "")
        if item_id:
            book.spine.append((item_id, ref.get("linear", "yes") != "no"))
    if not any(book.get_item_with_id(item_id) for item_id, _linear in book.spine):
        raise EpubError(tr("This is not a valid EPUB file."))
    _refuse_protected_text(archive, book)

    _read_toc(archive, book, spine.get("toc", "") if spine is not None else "")
    _name_chapters(book)
    return book


def chapter_bytes_as_utf8(data: bytes) -> bytes:
    """Chapter bytes as UTF-8, going by the byte order mark or the declared encoding."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace").encode("utf-8")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:]
    declared = _ENCODING_RE.match(data[:200]) or _CHARSET_RE.search(data[:2048])
    name = declared.group(1).decode("ascii").lower() if declared else "utf-8"
    if name in ("utf-8", "utf8", "us-ascii", "ascii"):
        return data
    try:
        return data.decode(name, errors="replace").encode("utf-8")
    except LookupError:
        return data


# -- XML helpers -----------------------------------------------------------


def _local(element: Any) -> str:
    tag = element.tag
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _children(element: Any, name: str) -> Iterator[Any]:
    if element is not None:
        yield from (child for child in element if _local(child) == name)


def _child(element: Any, name: str) -> Any:
    return next(_children(element, name), None)


def _text(element: Any) -> str:
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def _parse_xml(data: bytes) -> Any:
    """The root element, or None for XML that is malformed or declares entities."""
    try:
        return ElementTree.fromstring(data.lstrip(b"\x00 \t\r\n"))
    except (ElementTree.ParseError, DefusedXmlException, ValueError, LookupError):
        return None


# -- package document ------------------------------------------------------


def _package_path(archive: EpubArchive) -> str:
    container = archive.find(CONTAINER_PATH)
    if container is not None:
        root = _parse_xml(archive.read(container, MAX_DOCUMENT_BYTES))
        if root is not None:
            for element in root.iter():
                if _local(element) == "rootfile":
                    found = archive.find(resolve_epub_href(element.get("full-path", ""))[0])
                    if found is not None:
                        return found
    # Some books in circulation lack the container; the package is easy to recognise.
    for name in archive:
        if name.lower().endswith(".opf"):
            return name
    raise EpubError(tr("This is not a valid EPUB file."))


def _read_metadata(package: Any, book: EpubBook) -> None:
    metadata = _child(package, "metadata")
    if metadata is None:
        return
    # EPUB 2 files may nest the fields in <dc-metadata> and <x-metadata>.
    for element in metadata.iter():
        name = _local(element)
        if name == "meta":
            if element.get("name", "").lower() == "cover":
                book.metadata.setdefault(("OPF", "cover"), []).append(("", dict(element.attrib)))
        elif "purl.org/dc/" in str(element.tag):
            text = _text(element)
            if text:
                book.metadata.setdefault(("DC", name), []).append((text, dict(element.attrib)))


def _read_manifest(package: Any, package_path: str, archive: EpubArchive, book: EpubBook) -> None:
    for element in _children(_child(package, "manifest"), "item"):
        path = resolve_epub_href(element.get("href", ""), package_path)[0]
        name = archive.find(path)
        if name is None:
            continue
        item = EpubItem(
            archive, element.get("id", ""), name, element.get("media-type", ""), element.get("properties", ""),
        )
        book.add_item(item)
        if "cover-image" in item.properties:
            book.metadata.setdefault(("OPF", "cover"), []).insert(0, ("", {"content": item.id}))


def _refuse_protected_text(archive: EpubArchive, book: EpubBook) -> None:
    name = archive.find(ENCRYPTION_PATH)
    root = _parse_xml(archive.read(name, MAX_DOCUMENT_BYTES)) if name is not None else None
    if root is None:
        return
    protected = set()
    for entry in root.iter():
        if _local(entry) != "encrypteddata":
            continue
        algorithm = next((e.get("Algorithm", "") for e in entry.iter() if _local(e) == "encryptionmethod"), "")
        if algorithm not in _FONT_OBFUSCATION:
            protected.update(
                archive.find(resolve_epub_href(e.get("URI", ""))[0])
                for e in entry.iter() if _local(e) == "cipherreference"
            )
    for item_id, _linear in book.spine:
        item = book.get_item_with_id(item_id)
        if item is not None and item.file_name in protected:
            raise EpubError(tr("This book is copy-protected and cannot be shown."))


# -- table of contents -----------------------------------------------------


def _read_toc(archive: EpubArchive, book: EpubBook, ncx_id: str) -> None:
    """Prefer the EPUB 3 navigation document, then the NCX of EPUB 2."""
    for item in book.items:
        if "nav" in item.properties:
            book.toc = _toc_from_nav(archive.read(item.file_name, MAX_DOCUMENT_BYTES), item.file_name)
            if book.toc:
                return
    ncx = book.get_item_with_id(ncx_id) or next(
        (item for item in book.items if item.media_type == NCX_MEDIA_TYPE), None
    )
    if ncx is not None:
        root = _parse_xml(archive.read(ncx.file_name, MAX_DOCUMENT_BYTES))
        nav_map = _child(root, "navmap")
        if nav_map is not None:
            book.toc = _toc_from_ncx(nav_map, ncx.file_name, 0)
    if not book.toc:
        # No contents at all: list the chapters, so that the reader can still jump.
        for item_id, _linear in book.spine:
            item = book.get_item_with_id(item_id)
            if item is not None:
                title = posixpath.splitext(posixpath.basename(unquote(item.file_name)))[0]
                book.toc.append(TocLink(title, quote(unquote(item.file_name))))


def _link(title: str, href: str, base: str) -> TocLink:
    path, fragment = resolve_epub_href(href, base) if href else ("", "")
    target = quote(path) + (f"#{quote(fragment)}" if fragment else "")
    return TocLink(" ".join(title.split()), target)


def _toc_from_ncx(parent: Any, base: str, depth: int) -> list[TocNode]:
    nodes: list[TocNode] = []
    if depth >= MAX_TOC_DEPTH:
        return nodes
    for point in _children(parent, "navpoint"):
        content = _child(point, "content")
        link = _link(_text(_child(point, "navlabel")), content.get("src", "") if content is not None else "", base)
        children = _toc_from_ncx(point, base, depth + 1)
        nodes.append((link, children) if children else link)
    return nodes


class _NavParser(HTMLParser):
    """Collects the nested list of ``<nav epub:type="toc">``.

    Navigation documents are XHTML, but the HTML parser also copes with the named
    entities and unclosed tags that an XML parser would refuse.
    """

    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.navs: list[tuple[str, list[TocNode]]] = []
        #: Open lists, innermost last; an item owns the list that follows it.
        self._lists: list[list[TocNode]] = []
        self._label: Optional[list[str]] = None
        self._href = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "nav":
            values = {name: value or "" for name, value in attrs}
            self.navs.append((values.get("epub:type", "") or values.get("role", ""), []))
            self._lists = []
        elif not self.navs:
            return
        elif tag == "ol":
            if not self._lists:
                self._lists.append(self.navs[-1][1])
            else:
                self._open_child_list()
        elif tag in ("a", "span") and self._lists and self._label is None:
            self._label = []
            self._href = dict(attrs).get("href") or ""

    def _open_child_list(self) -> None:
        siblings = self._lists[-1]
        children: list[TocNode] = []
        if siblings and len(self._lists) < MAX_TOC_DEPTH:
            owner = siblings[-1]
            if isinstance(owner, tuple):
                children = owner[1]
            else:
                siblings[-1] = (owner, children)
        self._lists.append(children)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("a", "span") and self._label is not None:
            title = "".join(self._label)
            if title.strip() and self._lists:
                self._lists[-1].append(_link(title, self._href, self.base))
            self._label = None
        elif tag == "ol" and self._lists:
            self._lists.pop()

    def handle_data(self, data: str) -> None:
        if self._label is not None:
            self._label.append(data)


def _toc_from_nav(data: bytes, base: str) -> list[TocNode]:
    parser = _NavParser(base)
    parser.feed(chapter_bytes_as_utf8(data).decode("utf-8", errors="replace"))
    parser.close()
    for kind, nodes in parser.navs:
        if "toc" in kind.split() or kind == "doc-toc":
            return nodes
    return parser.navs[0][1] if parser.navs else []


def _name_chapters(book: EpubBook) -> None:
    """Give each chapter the title of the first contents entry that points to it."""
    stack: list[TocNode] = list(reversed(book.toc))
    while stack:
        node = stack.pop()
        link = node
        if isinstance(node, tuple):
            link, children = node
            stack.extend(reversed(children))
        item = book.get_item_with_href(link.href.partition("#")[0])
        if item is not None and not item.title:
            item.title = link.title


def displayable_chapter(data: bytes) -> tuple[str, bytes]:
    """The media type and bytes with which a browser engine can show a chapter.

    Browsers stop at the first error in XHTML, so a malformed chapter is served as
    HTML.  There a self-closing ``<title/>`` would swallow the whole text.
    """
    if _parse_xml(data) is not None:
        return "application/xhtml+xml", data
    text = chapter_bytes_as_utf8(data)
    text = re.sub(rb"<(title|script|style|a|div|p|span)\b([^<>]*)/>", rb"<\1\2></\1>", text, flags=re.IGNORECASE)
    return "text/html; charset=utf-8", text
