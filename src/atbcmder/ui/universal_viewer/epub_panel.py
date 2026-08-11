"""
epub_panel.py — EPUB data model, dataclasses, and resource URL scheme handler.

Provides EpubMeta, Chapter, TocEntry dataclasses, the _EpubModel loader class,
and (when ebooklib + PySide6-WebEngine are available) EpubUrlSchemeHandler for
serving in-EPUB resources to QWebEngineView.

Optional dependencies (graceful degradation when missing):
- ebooklib
- PySide6.QtWebEngineWidgets
- PySide6.QtWebEngineCore
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from PySide6.QtCore import Qt, QUrl, QBuffer, QIODevice, QByteArray
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeView,
    QPushButton, QLineEdit, QLabel, QMessageBox,
)
from PySide6.QtGui import QStandardItemModel, QStandardItem
from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr
from atbcmder.core.config import Config

try:
    import ebooklib  # noqa: F401
    from ebooklib import epub
    from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
    from PySide6.QtWebEngineCore import (  # noqa: F401
        QWebEngineUrlSchemeHandler,
        QWebEngineUrlRequestJob,
        QWebEngineProfile,
    )
    EBOOK_AVAILABLE = True
except ImportError:
    EBOOK_AVAILABLE = False


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class EpubMeta:
    """Dublin-Core metadata extracted from an EPUB package document."""

    title: str = ""
    author: str = ""
    language: str = ""
    publish_date: str = ""


@dataclass
class Chapter:
    """A single spine item (XHTML document) within the EPUB."""

    title: str
    href: str
    content_html: bytes
    media_type: str


@dataclass
class TocEntry:
    """One node in the EPUB Table of Contents (NCX/nav)."""

    title: str
    href: str
    children: list[TocEntry] = field(default_factory=list)
    #: Index into _EpubModel.spine; -1 when the entry has no matching spine item.
    chapter_index: int = -1


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class _EpubModel:
    """Pure-Python data model for an EPUB file.

    Loads and exposes metadata, the reading-order spine, and the table of
    contents.  No Qt objects are created here so the model can be used from
    worker threads or unit tests without a QApplication.

    Raises:
        RuntimeError: If :meth:`load` is called and ``ebooklib`` is not installed.
        Any exception propagated from ``ebooklib.epub.read_epub`` on corrupt
        or unreadable files.
    """

    def __init__(self) -> None:
        self.metadata: EpubMeta = EpubMeta()
        self.spine: list[Chapter] = []
        self.toc: list[TocEntry] = []
        self.book = None
        self._href_to_index: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load(self, filepath: str) -> None:
        """Parse the EPUB at *filepath* and populate model attributes.

        Args:
            filepath: Absolute (or relative) path to a ``.epub`` file.

        Raises:
            RuntimeError: When ``ebooklib`` is not available.
            FileNotFoundError: When *filepath* does not exist.
            Exception: Any exception raised by ``ebooklib`` during parsing.
        """
        if not EBOOK_AVAILABLE:
            raise RuntimeError(
                tr("ebooklib is not installed. Install it with: pip install ebooklib")
            )

        if not os.path.isfile(filepath):
            raise FileNotFoundError(
                tr("EPUB file not found: {path}").format(path=filepath)
            )

        self.book = epub.read_epub(filepath)

        self._parse_metadata(filepath)
        self._parse_spine()
        self.toc = self._build_toc(self.book.toc)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _parse_metadata(self, filepath: str) -> None:
        """Extract Dublin-Core metadata fields from the loaded book."""
        titles = self.book.get_metadata("DC", "title")
        self.metadata.title = titles[0][0] if titles else os.path.basename(filepath)

        creators = self.book.get_metadata("DC", "creator")
        self.metadata.author = creators[0][0] if creators else tr("Unknown Author")

        langs = self.book.get_metadata("DC", "language")
        self.metadata.language = langs[0][0] if langs else ""

        dates = self.book.get_metadata("DC", "date")
        self.metadata.publish_date = dates[0][0] if dates else ""

    def _parse_spine(self) -> None:
        """Build self.spine from the EPUB reading-order spine.

        Non-linear spine items (e.g. footnote sections marked linear=no) are
        still included so that the resource handler can serve their content;
        only the *chapter_index* assignment skips them if desired.  Currently
        we include all items so that off-spine hrefs resolve correctly.
        """
        self.spine = []
        self._href_to_index = {}

        for item_id, _linear in self.book.spine:
            item = self.book.get_item_with_id(item_id)
            if item is None:
                continue
            chapter = Chapter(
                title=item.title or "",
                href=item.file_name,
                content_html=item.get_content(),
                media_type=item.media_type,
            )
            idx = len(self.spine)
            self.spine.append(chapter)
            self._href_to_index[item.file_name] = idx

    def _build_toc(self, toc_items) -> list[TocEntry]:
        """Recursively convert ebooklib TOC items to :class:`TocEntry` nodes."""
        result: list[TocEntry] = []
        for item in toc_items:
            if isinstance(item, tuple) and len(item) == 2:
                # ebooklib represents nested sections as (Section, [children])
                section, nested = item
                href = section.href if hasattr(section, "href") else ""
                title = section.title if hasattr(section, "title") else ""
                entry = TocEntry(
                    title=title,
                    href=href,
                    chapter_index=self._get_index(href),
                )
                entry.children = self._build_toc(nested)
                result.append(entry)
            elif hasattr(item, "href"):
                # Plain Link
                entry = TocEntry(
                    title=getattr(item, "title", ""),
                    href=item.href,
                    chapter_index=self._get_index(item.href),
                )
                result.append(entry)
        return result

    def _get_index(self, href: str) -> int:
        """Return the spine index for *href*, stripping any fragment identifier."""
        base_href = href.split("#")[0] if href else ""
        return self._href_to_index.get(base_href, -1)


# ---------------------------------------------------------------------------
# URL scheme handler (only when Qt WebEngine is available)
# ---------------------------------------------------------------------------

if EBOOK_AVAILABLE:
    class EpubUrlSchemeHandler(QWebEngineUrlSchemeHandler):
        """Custom ``epub://`` URL scheme handler for QWebEngineView.

        Intercepts resource requests generated by EPUB HTML content (images,
        CSS, fonts, etc.) and serves them from the in-memory EPUB archive via
        ``ebooklib``.

        Usage::

            handler = EpubUrlSchemeHandler(book, parent=profile)
            profile.installUrlSchemeHandler(b"epub", handler)

        Args:
            book: An ``ebooklib.epub.EpubBook`` object (already loaded).
            parent: Optional Qt parent object (typically the QWebEngineProfile).
        """

        def __init__(self, book, parent=None) -> None:
            super().__init__(parent)
            self.book = book

        def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:  # noqa: N802
            """Serve the requested EPUB resource or fail with UrlNotFound.

            The ``epub://`` URL path maps directly to the EPUB item ``file_name``.
            A leading ``/`` is stripped before the lookup so that both
            ``epub:///OEBPS/image.png`` and ``epub://OEBPS/image.png`` resolve.
            """
            url: QUrl = job.requestUrl()
            path: str = url.path()
            if path.startswith("/"):
                path = path[1:]

            item = self.book.get_item_with_href(path)
            if item is not None:
                buf = QBuffer(job)
                buf.setData(QByteArray(item.get_content()))
                buf.open(QIODevice.OpenModeFlag.ReadOnly)
                job.reply(item.media_type.encode("utf-8"), buf)
            else:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
