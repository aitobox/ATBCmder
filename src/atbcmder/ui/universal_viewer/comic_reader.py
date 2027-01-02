"""Pages of comic book archives (CBZ, CBR, CB7, CBT), read one at a time into memory. Qt-free.

The container is recognised by its first bytes, because files called ``.cbr`` are often ZIP.
Nothing is unpacked to disk, and every read opens the archive again so that a page can be
read on any thread without a shared handle.
"""
from __future__ import annotations

import io
import os
import re
import tarfile
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import IO, Any, Iterable, Optional, cast

from atbcmder.core.archive_drivers import (
    ArchivePasswordRequired,
    ArchiveWrongPassword,
    RarDriver,
    decode_tar_filename,
    decode_zip_filename,
)
from atbcmder.core.i18n import tr

from .archive_tree_helper import _open_zip_reader
from .panel_job import JobContext
from .structured_panel import ViewerFileError

COMIC_EXTENSIONS = frozenset({".cbz", ".cbr", ".cb7", ".cbt"})
PAGE_EXTENSIONS = (".jpg", ".jpeg", ".jfif", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".jxl")
#: Larger pages are refused before they are unpacked.
MAX_PAGE_BYTES = 100 * 1024 * 1024
MAX_PAGES = 20_000
_MAX_INFO_BYTES = 1024 * 1024

#: ComicInfo.xml elements that are shown, in this order.
INFO_FIELDS = ("Title", "Series", "Number", "Volume", "Writer", "Penciller", "Publisher", "Genre", "LanguageISO",
               "Summary")


@dataclass(frozen=True)
class ComicPage:
    name: str
    size: int
    #: Position of the bytes in an uncompressed tar file.
    offset: int = -1


@dataclass
class ComicBook:
    path: str
    kind: str
    pages: list[ComicPage] = field(default_factory=list)
    info: dict[str, str] = field(default_factory=dict)
    year: str = ""
    right_to_left: bool = False
    password: Optional[str] = None


def natural_key(name: str) -> list[tuple[int, int, str]]:
    """Sort key that puts ``page_2`` before ``page_10``."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part)
            for part in re.split(r"(\d+)", name.casefold()) if part]


def _container(path: str) -> str:
    with open(path, "rb") as stream:
        head = stream.read(512)
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return "zip"
    if head.startswith(b"Rar!\x1a\x07"):
        return "rar"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    if tarfile.is_tarfile(path):
        return "tar"
    raise ViewerFileError(tr("This is not a readable comic book archive."))


def _is_page(name: str) -> bool:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return base.lower().endswith(PAGE_EXTENSIONS) and not base.startswith("._") and "__MACOSX/" not in name


def open_comic(path: str, password: Optional[str] = None, ctx: Optional[JobContext] = None) -> ComicBook:
    """List the pages of the comic at *path* in reading order."""
    book = ComicBook(path, _container(path), password=password)
    try:
        members = list(_members(book, ctx))
    except (zipfile.BadZipFile, tarfile.TarError, EOFError) as exc:
        raise ViewerFileError(tr("This is not a readable comic book archive.")) from exc
    book.pages = sorted((page for page in members if _is_page(page.name)), key=lambda page: natural_key(page.name))
    if not book.pages:
        raise ViewerFileError(tr("This comic book contains no pages."))
    info = next((page for page in members if page.name.rsplit("/", 1)[-1].lower() == "comicinfo.xml"), None)
    if info is not None and info.size <= _MAX_INFO_BYTES:
        _read_info(book, info)
    return book


def _members(book: ComicBook, ctx: Optional[JobContext]) -> Iterable[ComicPage]:
    found: Iterable[ComicPage]
    if book.kind == "zip":
        with zipfile.ZipFile(book.path) as archive:
            found = [ComicPage(decode_zip_filename(i), i.file_size) for i in archive.infolist() if not i.is_dir()]
    elif book.kind == "rar":
        driver = RarDriver(book.path, "r", password=book.password)
        try:
            found = [ComicPage(m.name, m.size) for m in driver.get_members() if not m.is_dir]
        finally:
            driver.close()
    elif book.kind == "7z":
        with _open_7z(book) as archive:
            found = [ComicPage(f.filename, f.uncompressed or 0) for f in archive.list() if not f.is_directory]
    else:
        found = _tar_members(book.path)
    for count, page in enumerate(found):
        if count >= MAX_PAGES:
            return
        if ctx is not None:
            ctx.check()
        yield page


def _tar_members(path: str) -> Iterable[ComicPage]:
    with tarfile.open(path, "r:*", errors="surrogateescape") as archive:
        plain = isinstance(archive.fileobj, io.BufferedReader)
        for member in archive:
            if member.isfile():
                yield ComicPage(decode_tar_filename(member.name), member.size, member.offset_data if plain else -1)


def _open_7z(book: ComicBook) -> Any:
    import lzma

    import py7zr
    try:
        archive = py7zr.SevenZipFile(book.path, "r", password=book.password)
    except py7zr.exceptions.PasswordRequired as exc:
        raise ArchivePasswordRequired(str(exc)) from exc
    except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError) as exc:
        if book.password:
            raise ArchiveWrongPassword(str(exc)) from exc
        raise ViewerFileError(tr("This is not a readable comic book archive.")) from exc
    if archive.needs_password() and not book.password:
        archive.close()
        raise ArchivePasswordRequired(book.path)
    return archive


def read_member(book: ComicBook, page: ComicPage) -> bytes:
    """The bytes of *page*, at most :data:`MAX_PAGE_BYTES`."""
    if page.size > MAX_PAGE_BYTES:
        raise ViewerFileError(tr("File too large"))
    if book.kind == "zip":
        return _read_zip(book, page)
    if book.kind == "rar":
        driver = RarDriver(book.path, "r", password=book.password)
        try:
            member = next(m for m in driver.get_members() if m.name == page.name)
            out = _LimitedBytes()
            driver.copy_member(member, out)
            return out.getvalue()
        finally:
            driver.close()
    if book.kind == "7z":
        return _read_7z(book, page)
    if page.offset >= 0:
        with open(book.path, "rb") as stream:
            stream.seek(page.offset)
            return stream.read(page.size)
    with tarfile.open(book.path, "r:*", errors="surrogateescape") as archive:
        for entry in archive:
            if decode_tar_filename(entry.name) == page.name and entry.isfile():
                with cast(IO[bytes], archive.extractfile(entry)) as source:
                    return source.read(MAX_PAGE_BYTES)
    raise ViewerFileError(tr("File is empty or missing."))


class _LimitedBytes(io.BytesIO):
    """Collects unpacked data and stops when an archive lied about the size."""

    def write(self, data: Any) -> int:
        if self.tell() + len(data) > MAX_PAGE_BYTES:
            raise ViewerFileError(tr("File too large"))
        return super().write(data)


def _read_zip(book: ComicBook, page: ComicPage) -> bytes:
    password = book.password.encode() if book.password else None
    with _open_zip_reader(book.path, book.password) as archive:
        entry = next(i for i in archive.infolist() if decode_zip_filename(i) == page.name)
        encrypted = bool(entry.flag_bits & 1)
        if encrypted and not password:
            raise ArchivePasswordRequired(page.name)
        try:
            with archive.open(entry, pwd=password) as source:
                return source.read(MAX_PAGE_BYTES)
        except (RuntimeError, zlib.error, zipfile.BadZipFile) as exc:
            if encrypted:
                raise ArchiveWrongPassword(page.name) from exc
            raise


def _read_7z(book: ComicBook, page: ComicPage) -> bytes:
    import lzma

    import py7zr
    with _open_7z(book) as archive:
        try:
            if hasattr(archive, "read"):  # py7zr before 1.0
                return archive.read([page.name])[page.name].read(MAX_PAGE_BYTES)
            factory = py7zr.io.BytesIOFactory(MAX_PAGE_BYTES)
            archive.extract(targets=[page.name], factory=factory)
            return factory.get(page.name).read()
        except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError, RuntimeError) as exc:
            if book.password:
                raise ArchiveWrongPassword(page.name) from exc
            raise


def _read_info(book: ComicBook, member: ComicPage) -> None:
    """Fill the fields of ``ComicInfo.xml``; a broken one is ignored."""
    from defusedxml import ElementTree
    from defusedxml.common import DefusedXmlException
    try:
        root = ElementTree.fromstring(read_member(book, member))
    except (ElementTree.ParseError, DefusedXmlException, ValueError, RuntimeError, OSError, ViewerFileError):
        return  # the pages are what matters
    for name in INFO_FIELDS:
        text = (root.findtext(name) or "").strip()
        if text:
            book.info[name] = text
    book.year = (root.findtext("Year") or "").strip()
    book.right_to_left = (root.findtext("Manga") or "").strip() == "YesAndRightToLeft"


def title_of(book: ComicBook) -> str:
    """``Series #3: Title``, or the file name without a ``ComicInfo.xml``."""
    series, number, title = (book.info.get(key, "") for key in ("Series", "Number", "Title"))
    if series and number:
        series = f"{series} #{number}"
    return ": ".join(filter(None, (series, title))) or os.path.basename(book.path)
