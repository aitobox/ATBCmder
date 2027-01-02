"""
EPUB reader panels and the book model behind them.

``epub_book`` parses the file without third-party EPUB libraries.
:class:`SimpleEpubPanel` renders chapters in a ``QTextBrowser`` and always works;
:class:`EpubPanel` uses Qt WebEngine when that optional module is enabled, with
``EpubUrlSchemeHandler`` serving the images, fonts and style sheets of the book.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Optional
from PySide6.QtCore import Qt, QUrl, QBuffer, QIODevice, QByteArray, QThreadPool, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeView,
    QPushButton, QLineEdit, QLabel, QFrame, QSlider, QSpinBox,
    QTextBrowser, QComboBox
)
from PySide6.QtGui import QColor, QIcon, QImage, QStandardItemModel, QStandardItem, QTextDocument, QTextCursor
from ..overflow_toolbar import OverflowController
from ..utils import lucide_icon
from ..main_window_support import _safe_delete_later
from . import epub_book as epub
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .epub_bookmarks import EpubBookmark, EpubBookmarkButton
from .epub_helpers import (
    ChapterLoadRunnable,
    EPUB_COLUMN_WIDTHS,
    EPUB_FONT_FAMILIES,
    EPUB_LINE_HEIGHTS,
    EpubBookSearcher,
    EpubMetadataDialog,
    build_epub_reader_css,
    resolve_epub_palette,
    wrap_simple_chapter_html,
)
from .epub_scheme import resolve_epub_href, webengine_enabled
from .footer_bar import CenteredFooterBar
from .panel_job import PanelJobSlot
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.config import Config
from atbcmder.core.theme_metrics import insets, space

def _detect_webengine_available() -> bool:
    return webengine_enabled()

#: Read by the optional package ``mobi``.
KINDLE_EXTENSIONS = frozenset({".mobi", ".azw3"})

WEBENGINE_AVAILABLE = _detect_webengine_available()

if WEBENGINE_AVAILABLE:
    # The probe above imports these only locally; bind them at module level so
    # the WebEngine-backed classes below can reference them.
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import (
        QWebEngineUrlSchemeHandler,
        QWebEngineUrlRequestJob,
        QWebEngineProfile,
        QWebEnginePage,
        QWebEngineScript,
        QWebEngineSettings,
    )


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
    publisher: str = ""
    identifier: str = ""
    description: str = ""
    authors: list[str] = field(default_factory=list)


class Chapter:
    """A single spine item (XHTML document) within the EPUB with lazy HTML loading."""

    def __init__(
        self,
        title: str,
        href: str,
        content_html: Optional[bytes] = None,
        media_type: str = "",
        *,
        _item: Any = None,
    ) -> None:
        self.title: str = title
        self.href: str = href
        self._content_html: Optional[bytes] = content_html
        self.media_type: str = media_type
        self._item: Any = _item

    @property
    def is_loaded(self) -> bool:
        """True once the chapter's XHTML bytes have been read into memory."""
        return self._content_html is not None

    @property
    def content_html(self) -> bytes:
        """Lazily read and cache the chapter's XHTML as UTF-8."""
        if self._content_html is None:
            if self._item is not None:
                raw = self._item.get_content()
                self._content_html = epub.chapter_bytes_as_utf8(bytes(raw)) if raw else b""
            else:
                self._content_html = b""
        return self._content_html

    @content_html.setter
    def content_html(self, value: Optional[bytes]) -> None:
        self._content_html = value


@dataclass
class TocEntry:
    """One node in the EPUB Table of Contents (NCX/nav)."""

    title: str
    href: str
    children: list[TocEntry] = field(default_factory=list)
    #: Index into _EpubModel.spine; -1 when the entry has no matching spine item.
    chapter_index: int = -1


def converter_for(filepath: str) -> Optional[Callable[[str], epub.EpubBook]]:
    """What turns *filepath* into a book, or ``None`` for EPUB files."""
    extension = os.path.splitext(filepath)[1].lower()
    if extension == ".fb2":
        from .fb2_reader import read_fb2
        return read_fb2
    if extension in KINDLE_EXTENSIONS:
        from .mobi_reader import read_mobi
        return read_mobi
    return None


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class _EpubModel:
    """Pure-Python data model for an EPUB file.

    Loads and exposes metadata, the reading-order spine, and the table of
    contents.  No Qt objects are created here so the model can be used from
    worker threads or unit tests without a QApplication.

    :meth:`load` raises :class:`epub_book.EpubError` for files that are damaged,
    copy-protected or not EPUB books at all.
    """

    def __init__(self) -> None:
        self.metadata: EpubMeta = EpubMeta()
        self.spine: list[Chapter] = []
        self.toc: list[TocEntry] = []
        self.book = None
        self._cover_bytes: Optional[bytes] = None
        self._href_to_index: dict[str, int] = {}
        self.chapter_page_starts: list[int] = []
        self.total_pages: int = 0

    def clear(self) -> None:
        """Release parsed EPUB book, spine chapters, TOC, and cover bytes."""
        self.metadata = EpubMeta()
        self.spine.clear()
        self.toc.clear()
        self.book = None
        self._cover_bytes = None
        self._href_to_index.clear()
        self.chapter_page_starts.clear()
        self.total_pages = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def cover_bytes(self) -> Optional[bytes]:
        """The cover image, read when it is first asked for."""
        if self._cover_bytes is None and self.book is not None:
            self._cover_bytes = self._extract_cover()
        return self._cover_bytes

    def load(self, filepath: str, book: Optional[epub.EpubBook] = None) -> None:
        """Parse the EPUB at *filepath*, or take the already parsed *book*, and populate model attributes lazily.

        Chapter XHTML payloads are NOT read eagerly into memory during load;
        each :class:`Chapter` loads on demand when rendered or searched.
        """
        if not os.path.isfile(filepath):
            raise FileNotFoundError(
                tr("EPUB file not found: {path}").format(path=filepath)
            )

        self.clear()
        self.book = book or epub.read_epub(filepath)

        self._parse_metadata(filepath)
        self._parse_spine()
        self.toc = self._build_toc(self.book.toc)

    def get_chapter_bytes(self, index: int) -> bytes:
        """Lazily load and return raw XHTML bytes for spine chapter *index*."""
        if not (0 <= index < len(self.spine)):
            return b""
        try:
            return self.spine[index].content_html
        except (epub.EpubError, OSError):  # searching goes on without a damaged chapter
            return b""

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _parse_metadata(self, filepath: str) -> None:
        """Extract Dublin-Core metadata fields from the loaded book."""
        titles = self.book.get_metadata("DC", "title")
        self.metadata.title = titles[0][0] if titles else os.path.basename(filepath)

        creators = self.book.get_metadata("DC", "creator") or []
        authors = [str(c[0]).strip() for c in creators if c and c[0]]
        self.metadata.authors = authors
        self.metadata.author = authors[0] if authors else tr("Unknown Author")

        langs = self.book.get_metadata("DC", "language")
        self.metadata.language = langs[0][0] if langs else ""

        dates = self.book.get_metadata("DC", "date")
        self.metadata.publish_date = dates[0][0] if dates else ""

        publishers = self.book.get_metadata("DC", "publisher")
        self.metadata.publisher = publishers[0][0] if publishers else ""

        identifiers = self.book.get_metadata("DC", "identifier")
        self.metadata.identifier = identifiers[0][0] if identifiers else ""

        descriptions = self.book.get_metadata("DC", "description")
        self.metadata.description = descriptions[0][0] if descriptions else ""

    def _extract_cover(self) -> Optional[bytes]:
        """Extract cover image bytes from OPF metadata or manifest items."""
        if self.book is None:
            return None
        try:
            # 1. OPF <meta name="cover" content="cover-id"/>
            opf_meta = self.book.get_metadata("OPF", "cover") or []
            for entry in opf_meta:
                attrs = entry[1] if len(entry) > 1 and isinstance(entry[1], dict) else {}
                cover_id = attrs.get("content") or (entry[0] if entry else None)
                if cover_id:
                    item = self.book.get_item_with_id(cover_id)
                    if item is not None:
                        data = item.get_content()
                        if data:
                            return bytes(data)

            # 2. Item explicitly marked as cover or image with 'cover' in id/filename
            items = list(self.book.get_items() or [])
            for item in items:
                media_type = (getattr(item, "media_type", "") or "").lower()
                item_id = (getattr(item, "id", "") or "").lower()
                fname = (getattr(item, "file_name", "") or "").lower()
                if media_type.startswith("image/") and ("cover" in item_id or "cover" in fname):
                    data = item.get_content()
                    if data:
                        return bytes(data)
        except Exception:  # malformed EPUB cover metadata or archive entry; omit cover
            return None
        return None

    def _parse_spine(self) -> None:
        """Build self.spine lazily without eagerly calling item.get_content()."""
        self.spine = []
        self._href_to_index = {}
        self.chapter_page_starts = []
        self.total_pages = 0

        for item_id, _linear in self.book.spine:
            item = self.book.get_item_with_id(item_id)
            if item is None:
                continue
            # Estimate pages without calling get_content() so chapter bytes stay lazy.
            size = getattr(item, "content_size", None)
            est_len = size if isinstance(size, int) else 2000
            chapter = Chapter(
                title=item.title or "",
                href=item.file_name,
                content_html=None,
                media_type=item.media_type,
                _item=item,
            )
            idx = len(self.spine)
            self.spine.append(chapter)
            self._href_to_index[resolve_epub_href(item.file_name)[0]] = idx

            pages = max(1, est_len // 2000)
            self.chapter_page_starts.append(self.total_pages + 1)
            self.total_pages += pages

    def page_to_chapter(self, target_page: int) -> tuple[int, float]:
        """Convert a global page number to (chapter_index, scroll_percent)."""
        if not self.spine:
            return (0, 0.0)
        target_page = max(1, min(target_page, self.total_pages))
        
        idx = 0
        for i, start_p in enumerate(self.chapter_page_starts):
            if start_p <= target_page:
                idx = i
            else:
                break
                
        ch_start = self.chapter_page_starts[idx]
        ch_pages = (self.chapter_page_starts[idx+1] - ch_start) if idx + 1 < len(self.chapter_page_starts) else (self.total_pages - ch_start + 1)
        offset_pages = target_page - ch_start
        scroll_percent = offset_pages / ch_pages if ch_pages > 0 else 0.0
        
        return (idx, scroll_percent)

    def chapter_to_page(self, chapter_index: int, scroll_percent: float = 0.0) -> int:
        """Convert a chapter index and scroll percentage to a global page number."""
        if not (0 <= chapter_index < len(self.spine)):
            return 1
            
        ch_start = self.chapter_page_starts[chapter_index]
        ch_pages = (self.chapter_page_starts[chapter_index+1] - ch_start) if chapter_index + 1 < len(self.chapter_page_starts) else (self.total_pages - ch_start + 1)
        
        offset = int(ch_pages * scroll_percent)
        return ch_start + offset

    def _build_toc(self, toc_items: list) -> list[TocEntry]:
        """Recursively convert the contents of the book to :class:`TocEntry` nodes."""
        result: list[TocEntry] = []
        for item in toc_items:
            if isinstance(item, tuple) and len(item) == 2:
                # An entry with entries of its own is a (link, [children]) pair.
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

    def _get_index(self, href: str, base_href: str = "") -> int:
        """Return the spine index for *href* (fragment stripped, path normalised)."""
        return self.spine_index_for(href, base_href)

    def item_for_href(self, href: str, base_href: str = ""):
        """Return the book item for *href* resolved against *base_href*, or None."""
        if self.book is None:
            return None
        path, _fragment = resolve_epub_href(href, base_href)
        if not path:
            return None
        item = self.book.get_item_with_href(path)
        if item is not None:
            return item
        for candidate in self.book.get_items():
            if resolve_epub_href(getattr(candidate, "file_name", "") or "")[0] == path:
                return candidate
        return None

    def spine_index_for(self, href: str, base_href: str = "") -> int:
        path, _fragment = resolve_epub_href(href, base_href)
        return self._href_to_index.get(path, -1)


# ---------------------------------------------------------------------------
# URL scheme handler (only when Qt WebEngine is available)
# ---------------------------------------------------------------------------

if WEBENGINE_AVAILABLE:
    class EpubUrlSchemeHandler(QWebEngineUrlSchemeHandler):
        """Custom ``epub://`` URL scheme handler for QWebEngineView.

        Intercepts resource requests generated by EPUB HTML content (images,
        CSS, fonts, etc.) and serves them from the EPUB archive.

        Usage::

            handler = EpubUrlSchemeHandler(book, parent=profile)
            profile.installUrlSchemeHandler(b"epub", handler)

        Args:
            book: The :class:`epub_book.EpubBook` being read.
            parent: Optional Qt parent object (typically the QWebEngineProfile).
        """

        def __init__(self, book: Any, parent=None) -> None:
            super().__init__(parent)
            self.book = book

        def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
            """Serve the requested EPUB resource or fail with UrlNotFound.

            The ``epub://`` URL path maps directly to the EPUB item ``file_name``.
            A leading ``/`` is stripped before the lookup so that both
            ``epub:///OEBPS/image.png`` and ``epub://OEBPS/image.png`` resolve.
            """
            url: QUrl = job.requestUrl()
            path, _fragment = resolve_epub_href(url.path(QUrl.ComponentFormattingOption.FullyEncoded))
            item = self.book.get_item_with_href(path) if path else None
            if item is None and path:
                for candidate in self.book.get_items():
                    if resolve_epub_href(getattr(candidate, "file_name", "") or "")[0] == path:
                        item = candidate
                        break
            if item is None:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
                return
            try:
                data = item.get_content()
            except (epub.EpubError, OSError):
                job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
                return
            media_type = item.media_type or "application/octet-stream"
            if media_type == "application/xhtml+xml":
                media_type, data = epub.displayable_chapter(data)
            buf = QBuffer(job)
            buf.setData(QByteArray(data))
            buf.open(QIODevice.OpenModeFlag.ReadOnly)
            job.reply(media_type.encode("utf-8"), buf)


# ---------------------------------------------------------------------------
# Reader behaviour shared by both panels
# ---------------------------------------------------------------------------

class _EpubReaderBase(BaseViewerPanel):
    """Behaviour shared by the WebEngine and QTextBrowser EPUB readers.

    Provides the inline load-error banner, Light/Sepia/Dark/Follow-System
    themes, typography controls (font family, line height, column width),
    full-book cross-chapter search, Cover & Metadata dialog, TOC filler,
    and translated toolbar strings.
    """

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".epub", ".fb2"})
    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM

    #: Emitted once a chapter finishes rendering (sync or async).
    chapter_loaded = Signal(int)

    def _init_reader_state(self) -> None:
        self._theme_mode: str = "system"  # "light" | "sepia" | "dark" | "system"
        self._font_family_key: str = "system"
        self._line_height: float = 1.6
        self._column_width_px: int = 720
        self._searcher: Optional[EpubBookSearcher] = None
        self._pending_search_query: str = ""
        self._pending_search_occurrence: int = -1
        self._book_job = PanelJobSlot(self)

    def _build_reader_toolbar(
        self,
        *,
        on_prev: Any,
        on_next: Any,
    ) -> QWidget:
        """Build the shared EPUB reader toolbar with theme, typography, info, and search."""
        self._toolbar = QWidget(self)
        tb = QHBoxLayout(self._toolbar)
        tb.setContentsMargins(*insets("xs"))
        tb.setSpacing(space("xs"))

        self.prev_btn = QPushButton("")
        self.prev_btn.setIcon(lucide_icon("chevron-left", 16) or QIcon())
        self.prev_btn.setToolTip(tr("Previous chapter"))
        self.prev_btn.clicked.connect(on_prev)

        self.next_btn = QPushButton("")
        self.next_btn.setIcon(lucide_icon("chevron-right", 16) or QIcon())
        self.next_btn.setToolTip(tr("Next chapter"))
        self.next_btn.clicked.connect(on_next)

        self.zoom_out_btn = QPushButton("A-")
        self.zoom_out_btn.setToolTip(tr("Decrease font size"))
        self.zoom_out_btn.clicked.connect(lambda: self._adjust_font(-2))

        self.zoom_in_btn = QPushButton("A+")
        self.zoom_in_btn.setToolTip(tr("Increase font size"))
        self.zoom_in_btn.clicked.connect(lambda: self._adjust_font(2))

        self.theme_btn = QPushButton("🌙")
        self.theme_btn.setToolTip(tr("Toggle night mode"))
        self.theme_btn.setCheckable(True)
        self.theme_btn.setChecked(self._dark_mode)
        self.theme_btn.setText("☀️" if self._dark_mode else "🌙")
        self.theme_btn.clicked.connect(self._toggle_theme)

        # Theme switcher: Light / Sepia / Dark / Follow System
        self.theme_combo = QComboBox(self._toolbar)
        self.theme_combo.addItem(tr("Light"), "light")
        self.theme_combo.addItem(tr("Sepia"), "sepia")
        self.theme_combo.addItem(tr("Dark"), "dark")
        self.theme_combo.addItem(tr("Follow System"), "system")
        self.theme_combo.setCurrentIndex(3)  # Follow System default
        self.theme_combo.setToolTip(tr("Reader Theme"))
        self.theme_combo.currentIndexChanged.connect(self._on_theme_combo_changed)

        # Font family selector
        self.font_combo = QComboBox(self._toolbar)
        font_labels = {
            "system": tr("System Font"),
            "serif": tr("Serif"),
            "sans": tr("Sans-Serif"),
            "mono": tr("Monospace"),
            "georgia": "Georgia",
            "palatino": "Palatino",
        }
        for key, _css in EPUB_FONT_FAMILIES:
            self.font_combo.addItem(font_labels.get(key, key), key)
        self.font_combo.setToolTip(tr("Font Family"))
        self.font_combo.currentIndexChanged.connect(self._on_font_combo_changed)

        # Line-height selector
        self.line_height_combo = QComboBox(self._toolbar)
        for lh in EPUB_LINE_HEIGHTS:
            self.line_height_combo.addItem(f"{lh:.1f}×", lh)
        self.line_height_combo.setCurrentIndex(2)  # 1.6×
        self.line_height_combo.setToolTip(tr("Line Height"))
        self.line_height_combo.currentIndexChanged.connect(self._on_line_height_changed)

        # Column width selector
        self.width_combo = QComboBox(self._toolbar)
        width_labels = {
            "narrow": tr("Narrow"),
            "medium": tr("Medium"),
            "wide": tr("Wide"),
            "full": tr("Full Width"),
        }
        for key, px in EPUB_COLUMN_WIDTHS:
            self.width_combo.addItem(width_labels.get(key, key), px)
        self.width_combo.setCurrentIndex(1)  # Medium (720px)
        self.width_combo.setToolTip(tr("Reading Width"))
        self.width_combo.currentIndexChanged.connect(self._on_width_combo_changed)

        # Cover & Metadata dialog trigger
        self.info_btn = QPushButton(tr("Info"), self._toolbar)
        self.info_btn.setToolTip(tr("Book Cover & Metadata"))
        self.info_btn.clicked.connect(self.show_metadata_dialog)

        self.bookmark_btn = EpubBookmarkButton(
            self._toolbar,
            filepath=lambda: self.filepath,
            place=self._current_place,
            page_of=lambda b: self.model.chapter_to_page(b.chapter, b.percent),
            open_bookmark=self._open_bookmark,
        )
        self.addAction(self.bookmark_btn.toggle_action)
        self.bookmark_btn.toggle_action.setShortcutContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )

        # Cross-chapter search controls
        self.search_input = QLineEdit(self._toolbar)
        self.search_input.setPlaceholderText(tr("Search…"))
        self.search_input.setMinimumWidth(90)
        self.search_input.setMaximumWidth(180)
        self.search_input.returnPressed.connect(self._find_next)
        self.search_input.textChanged.connect(self._on_search_query_changed)

        self.search_prev_btn = QPushButton("‹", self._toolbar)
        self.search_prev_btn.setFixedWidth(26)
        self.search_prev_btn.setToolTip(tr("Previous Match"))
        self.search_prev_btn.clicked.connect(self._find_prev)

        self.search_next_btn = QPushButton("›", self._toolbar)
        self.search_next_btn.setFixedWidth(26)
        self.search_next_btn.setToolTip(tr("Next Match"))
        self.search_next_btn.clicked.connect(self._find_next)

        self.search_count_lbl = QLabel("", self._toolbar)

        tb.addWidget(self.prev_btn)
        tb.addWidget(self.next_btn)
        tb.addSpacing(6)
        tb.addWidget(self.zoom_out_btn)
        tb.addWidget(self.zoom_in_btn)
        tb.addWidget(self.theme_btn)
        tb.addWidget(self.theme_combo)
        tb.addWidget(self.font_combo)
        tb.addWidget(self.line_height_combo)
        tb.addWidget(self.width_combo)
        tb.addWidget(self.bookmark_btn)
        tb.addWidget(self.info_btn)
        tb.addStretch()
        tb.addWidget(self.search_input)
        tb.addWidget(self.search_prev_btn)
        tb.addWidget(self.search_next_btn)
        tb.addWidget(self.search_count_lbl)
        return self._toolbar

    # -- bookmarks ---------------------------------------------------------

    def _scroll_fraction(self) -> float:
        """How far down the chapter the reader is, 0 to 1 (overridden per reader)."""
        return 0.0

    def _current_place(self) -> Optional[EpubBookmark]:
        index = self._current_chapter_index
        if not self._is_loaded or not (0 <= index < len(self.model.spine)):
            return None
        chapter = self.model.spine[index]
        title = chapter.title or self.model.metadata.title
        return EpubBookmark(index, self._scroll_fraction(), title)

    def _open_bookmark(self, bookmark: EpubBookmark) -> None:
        self._load_chapter(
            min(bookmark.chapter, len(self.model.spine) - 1), scroll_percent=bookmark.percent
        )

    def _current_palette(self):
        return resolve_epub_palette(getattr(self, "_theme_mode", "system"), _app_is_dark())

    def _current_font_css(self) -> str:
        key = getattr(self, "_font_family_key", "system")
        for k, css in EPUB_FONT_FAMILIES:
            if k == key:
                return css
        return ""

    def set_reader_theme(self, mode: str) -> None:
        """Set reader theme to ``'light'``, ``'sepia'``, ``'dark'``, or ``'system'``."""
        if mode not in ("light", "sepia", "dark", "system"):
            return
        self._theme_mode = mode
        combo = getattr(self, "theme_combo", None)
        if combo is not None:
            idx = combo.findData(mode)
            if idx >= 0 and combo.currentIndex() != idx:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        resolved = self._current_palette()
        self._dark_mode = resolved.key == "dark"
        button = getattr(self, "theme_btn", None)
        if button is not None:
            button.blockSignals(True)
            button.setChecked(self._dark_mode)
            button.blockSignals(False)
            button.setText("☀️" if self._dark_mode else "🌙")
        self._refresh_theme()

    def _on_theme_combo_changed(self, index: int) -> None:
        mode = self.theme_combo.itemData(index)
        if isinstance(mode, str):
            self.set_reader_theme(mode)

    def set_font_family(self, family_key: str) -> None:
        """Set reading font family preset."""
        self._font_family_key = family_key
        combo = getattr(self, "font_combo", None)
        if combo is not None:
            idx = combo.findData(family_key)
            if idx >= 0 and combo.currentIndex() != idx:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        self._refresh_theme()

    def _on_font_combo_changed(self, index: int) -> None:
        key = self.font_combo.itemData(index)
        if isinstance(key, str):
            self.set_font_family(key)

    def set_line_height(self, value: float) -> None:
        """Set reading line-height multiplier."""
        self._line_height = max(1.0, min(2.5, float(value)))
        combo = getattr(self, "line_height_combo", None)
        if combo is not None:
            for i in range(combo.count()):
                if abs(float(combo.itemData(i)) - self._line_height) < 0.05:
                    if combo.currentIndex() != i:
                        combo.blockSignals(True)
                        combo.setCurrentIndex(i)
                        combo.blockSignals(False)
                    break
        self._refresh_theme()

    def _on_line_height_changed(self, index: int) -> None:
        val = self.line_height_combo.itemData(index)
        if isinstance(val, (int, float)):
            self.set_line_height(float(val))

    def set_column_width(self, max_width_px: int) -> None:
        """Set reading column max-width in pixels (0 = full width)."""
        self._column_width_px = max(0, int(max_width_px))
        combo = getattr(self, "width_combo", None)
        if combo is not None:
            idx = combo.findData(self._column_width_px)
            if idx >= 0 and combo.currentIndex() != idx:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        self._refresh_theme()

    def _on_width_combo_changed(self, index: int) -> None:
        val = self.width_combo.itemData(index)
        if isinstance(val, int):
            self.set_column_width(val)

    def show_metadata_dialog(self) -> None:
        """Open the Cover & Metadata dialog for the currently loaded EPUB."""
        model = getattr(self, "model", None)
        if model is None:
            return
        dlg = EpubMetadataDialog(model, parent=self)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def _on_search_query_changed(self, text: str) -> None:
        if self._searcher is not None:
            self._searcher.reset()
        lbl = getattr(self, "search_count_lbl", None)
        if lbl is not None and not text.strip():
            lbl.setText("")

    def show_search_bar(self) -> None:
        if hasattr(self, "search_input"):
            self.search_input.setFocus()
            self.search_input.selectAll()

    def find_next(self) -> None:
        self._find_next()

    def find_prev(self) -> None:
        self._find_prev()

    def zoom_in(self) -> None:
        self._adjust_font(2)

    def zoom_out(self) -> None:
        self._adjust_font(-2)

    def reset_zoom(self) -> None:
        self._font_size_pt = 16
        self._refresh_theme()

    def _adjust_font(self, delta: int) -> None:
        self._font_size_pt = max(10, min(28, self._font_size_pt + delta))
        self._refresh_theme()

    def _find_next(self) -> None:
        """Overridden by concrete readers."""

    def _find_prev(self) -> None:
        """Overridden by concrete readers."""

    def _init_error_banner(self, layout: QVBoxLayout) -> None:
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("EpubErrorBanner")
        self.error_banner.setStyleSheet(
            "QFrame#EpubErrorBanner { background: rgba(255, 59, 48, 0.14); "
            "border-bottom: 1px solid rgba(255, 59, 48, 0.45); }"
        )
        row = QHBoxLayout(self.error_banner)
        row.setContentsMargins(*insets("md", "xs"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        self.error_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

    @property
    def is_loading(self) -> bool:
        return self._book_job.is_running

    def _read_book(self, filepath: str) -> None:
        """EPUB files open at once; other formats are converted in the background first."""
        self._book_job.cancel()
        reader = converter_for(filepath)
        if reader is None:
            self._show_book(filepath)
            return
        self._hide_load_error()
        self.model.clear()
        self._is_loaded = False  # there is no place in the book to remember yet
        self._book_job.start(lambda _ctx: reader(filepath), on_done=self._on_book_read, on_error=self._on_book_error)

    def _on_book_read(self, book: epub.EpubBook) -> None:
        self._show_book(self.filepath, book)

    def _show_book(self, filepath: str, book: Optional[epub.EpubBook] = None) -> None:
        raise NotImplementedError

    def _on_book_error(self, exc: Exception) -> None:
        self._is_loaded = False
        self.status_lbl.setText("")
        self.page_total_lbl.setText("/ 0")
        self._show_load_error(exc)

    def _load_error_text(self) -> str:
        if converter_for(self.filepath) is not None:
            return self._load_error
        return safe_tr("Failed to load EPUB:\n%s", self._load_error)

    def _show_load_error(self, exc: Exception) -> None:
        self._load_error = str(exc)
        self.error_label.setText(self._load_error_text())
        self.error_banner.show()

    def _hide_load_error(self) -> None:
        self._load_error = ""
        if hasattr(self, "error_banner"):
            self.error_banner.hide()

    def _init_theme_sync(self) -> None:
        """Start in the app's appearance and follow later theme switches."""
        self._dark_mode = _app_is_dark()
        self.bind_theme(self._on_app_theme_changed)

    def _on_app_theme_changed(self, _theme: str = "") -> None:
        if getattr(self, "_theme_mode", "system") == "system":
            self._set_dark_mode(_app_is_dark())

    def _set_dark_mode(self, dark: bool) -> None:
        self._dark_mode = dark
        if getattr(self, "_theme_mode", "system") != "system":
            self._theme_mode = "dark" if dark else "light"
            combo = getattr(self, "theme_combo", None)
            if combo is not None:
                idx = combo.findData(self._theme_mode)
                if idx >= 0:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(idx)
                    combo.blockSignals(False)
        button = getattr(self, "theme_btn", None)
        if button is not None:
            button.blockSignals(True)
            button.setChecked(dark)
            button.blockSignals(False)
            button.setText("☀️" if dark else "🌙")
        self._refresh_theme()

    def _refresh_theme(self) -> None:
        """Re-render with the current theme and typography (overridden per reader)."""

    def _populate_toc(self, entries: list[TocEntry], parent_item: QStandardItem) -> None:
        for entry in entries:
            item = QStandardItem(entry.title)
            item.setEditable(False)
            item.setData(entry, Qt.ItemDataRole.UserRole)
            parent_item.appendRow(item)
            if entry.children:
                self._populate_toc(entry.children, item)

    def text_parts(self) -> Iterator[str]:
        from PySide6.QtGui import QTextDocumentFragment
        for chapter in self.model.spine:
            markup = chapter.content_html.decode("utf-8", "replace")
            yield QTextDocumentFragment.fromHtml(markup).toPlainText()

    def summary_lines(self) -> list[str]:
        meta = self.model.metadata
        facts = (
            (tr("Title:"), meta.title), (tr("Author:"), meta.author), (tr("Publisher:"), meta.publisher),
            (tr("Language:"), meta.language))
        return [f"{label} {value}" for label, value in facts if value]

    def retranslate_ui(self) -> None:
        """Re-apply localized tooltips, combo labels, and search placeholder."""
        for name, text in (
            ("prev_btn", tr("Previous chapter")),
            ("next_btn", tr("Next chapter")),
            ("zoom_out_btn", tr("Decrease font size")),
            ("zoom_in_btn", tr("Increase font size")),
            ("theme_btn", tr("Toggle night mode")),
            ("theme_combo", tr("Reader Theme")),
            ("font_combo", tr("Font Family")),
            ("line_height_combo", tr("Line Height")),
            ("width_combo", tr("Reading Width")),
            ("info_btn", tr("Book Cover & Metadata")),
            ("search_prev_btn", tr("Previous Match")),
            ("search_next_btn", tr("Next Match")),
        ):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setToolTip(text)
        if hasattr(self, "info_btn"):
            self.info_btn.setText(tr("Info"))
        if hasattr(self, "bookmark_btn"):
            self.bookmark_btn.retranslate_ui()
        if hasattr(self, "theme_combo") and self.theme_combo.count() >= 4:
            self.theme_combo.setItemText(0, tr("Light"))
            self.theme_combo.setItemText(1, tr("Sepia"))
            self.theme_combo.setItemText(2, tr("Dark"))
            self.theme_combo.setItemText(3, tr("Follow System"))
        if hasattr(self, "font_combo") and self.font_combo.count() >= 4:
            self.font_combo.setItemText(0, tr("System Font"))
            self.font_combo.setItemText(1, tr("Serif"))
            self.font_combo.setItemText(2, tr("Sans-Serif"))
            self.font_combo.setItemText(3, tr("Monospace"))
        if hasattr(self, "width_combo") and self.width_combo.count() >= 4:
            self.width_combo.setItemText(0, tr("Narrow"))
            self.width_combo.setItemText(1, tr("Medium"))
            self.width_combo.setItemText(2, tr("Wide"))
            self.width_combo.setItemText(3, tr("Full Width"))
        if hasattr(self, "search_input"):
            self.search_input.setPlaceholderText(tr("Search…"))
        if getattr(self, "_load_error", ""):
            self.error_label.setText(self._load_error_text())
        if hasattr(self, "_update_status") and getattr(self, "model", None) is not None:
            self._update_status()


def _app_is_dark() -> bool:
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return bool(ThemeManager.instance().is_dark())
    except Exception:  # Theme manager unavailable (tests / early startup).
        return False


class EpubPanel(_EpubReaderBase):
    """EPUB reader panel for the Universal Viewer.

    With *PySide6-WebEngine* it renders a full reader with a TOC tree, paginated
    chapter navigation, font-size controls, night-mode toggle, in-page search,
    bookmarks and persistent reading progress.  Without it the panel shows a
    plain installation hint; :class:`SimpleEpubPanel` is used in that case.
    """

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".epub", ".fb2"})
    REQUIRED_PACKAGES: list[str] = ["PySide6-WebEngine"]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self.model: _EpubModel = _EpubModel()
        self._current_chapter_index: int = 0
        self._dark_mode: bool = False
        self._load_error: str = ""
        self._init_reader_state()
        self._init_theme_sync()
        self._font_size_pt: int = 16
        self._pending_scroll_y: int = 0
        self._pending_scroll_percent: float = 0.0
        self._current_page: int = 1
        self._current_scroll_y: int = 0
        self._load_finished_connected: bool = False
        self.filepath: str = ""

        if not WEBENGINE_AVAILABLE:
            hint = QLabel(
                safe_tr("This needs the optional Python package '%s'.", "PySide6-WebEngine")
            )
            hint.setWordWrap(True)
            self._main_layout.addWidget(hint)
            return

        # ── Toolbar ──────────────────────────────────────────────────────────
        self._searcher = EpubBookSearcher(self.model)
        self._main_layout.addWidget(
            self._build_reader_toolbar(on_prev=self._nav_prev, on_next=self._nav_next)
        )
        self._init_error_banner(self._main_layout)
        self._toolbar_overflow = OverflowController(self._toolbar)

        # ── Splitter: TOC tree | web view ────────────────────────────────────
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self.toc_view = QTreeView(self.splitter)
        self.toc_view.setHeaderHidden(True)
        self.toc_view.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)
        self.toc_view.setMinimumWidth(120)
        self.toc_model = QStandardItemModel()
        self.toc_view.setModel(self.toc_model)
        self.toc_view.activated.connect(self._toc_activated)

        self.web_view = QWebEngineView(self.splitter)  # type: ignore[name-defined]
        self.web_view.loadFinished.connect(self._apply_styles)
        self._load_finished_connected = True

        self.splitter.addWidget(self.toc_view)
        self.splitter.addWidget(self.web_view)
        self.splitter.setSizes([220, 780])  # default 220 px for TOC
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        self._main_layout.addWidget(self.splitter, stretch=1)

        # ── Bottom Bar: Status and Page Jump ─────────────────────────────────
        self.bottom_widget = CenteredFooterBar(self)
        self.bottom_widget.setObjectName("EpubFooter")

        self.status_lbl = QLabel(self.bottom_widget)
        self.bottom_widget.left_layout.addWidget(self.status_lbl)

        self.page_slider = QSlider(Qt.Orientation.Horizontal, self.bottom_widget)
        self.page_slider.setMinimum(1)
        self.page_slider.setMinimumWidth(150)
        self.page_slider.setTracking(False)  # only emit valueChanged when released
        self.page_slider.valueChanged.connect(self._on_page_jumped)

        self.page_spinbox = QSpinBox(self.bottom_widget)
        self.page_spinbox.setMinimum(1)
        self.page_spinbox.setKeyboardTracking(False)
        self.page_spinbox.valueChanged.connect(self._on_page_jumped)

        self.page_total_lbl = QLabel("/ 0", self.bottom_widget)

        self.bottom_widget.center_layout.addWidget(self.page_spinbox)
        self.bottom_widget.center_layout.addWidget(self.page_total_lbl)

        self.bottom_widget.right_layout.addWidget(self.page_slider)

        self._main_layout.addWidget(self.bottom_widget)

    # -----------------------------------------------------------------------
    # Public interface
    # -----------------------------------------------------------------------

    def _on_web_scroll_changed(self, pos: Any) -> None:
        """Track the latest web view vertical scroll offset synchronously."""
        try:
            self._current_scroll_y = max(0, int(pos.y()))
        except (AttributeError, TypeError, ValueError):
            pass

    def _harden_page(self, page: Any) -> None:
        """Books are documents: none of their scripts run, and nothing flashes white."""
        settings = getattr(page, "settings", None)
        if callable(settings):
            # The reader's own style sheet is injected from a separate script world.
            settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
        if hasattr(page, "setBackgroundColor"):
            page.setBackgroundColor(QColor(self._current_palette().bg))

    def _scroll_fraction(self) -> float:
        page = self.web_view.page()
        hidden = page.contentsSize().height() - self.web_view.height()
        return min(1.0, max(0.0, self._current_scroll_y / hidden)) if hidden > 0 else 0.0

    def _save_current_progress_sync(self) -> None:
        """Persist current chapter and scroll offset for the currently loaded book."""
        if not self._is_loaded or not self.filepath or not self.model.spine:
            return
        key = self._get_progress_key()
        Config().set(
            "viewer",
            key,
            {
                "chapter": self._current_chapter_index,
                "scroll_y": self._current_scroll_y,
            },
        )

    def load(self, filepath: str) -> None:
        """Load the EPUB at *filepath* and display the first (or saved) chapter.

        Args:
            filepath: Absolute path to the ``.epub`` file.
        """
        if WEBENGINE_AVAILABLE:
            self._save_current_progress_sync()
            self.toc_model.clear()

        self._is_loaded = True
        self.filepath = filepath
        self._current_chapter_index = 0
        self._pending_scroll_y = 0
        self._pending_scroll_percent = 0.0
        self._current_page = 1
        self._current_scroll_y = 0

        if not WEBENGINE_AVAILABLE:
            return

        self._read_book(filepath)

    def _show_book(self, filepath: str, book: Optional[epub.EpubBook] = None) -> None:
        try:
            self.model.load(filepath, book)
        except Exception as exc:
            self._on_book_error(exc)
            return
        self._is_loaded = True
        self._hide_load_error()
        if self._searcher is not None:
            self._searcher.reset()
        self.search_count_lbl.setText("")

        # Each profile is isolated per book so that resources don't bleed
        # across files opened in the same session.
        old_page = self.web_view.page()
        old_profile = getattr(self, "profile", None)
        old_handler = getattr(self, "scheme_handler", None)

        self.profile = QWebEngineProfile(self)  # type: ignore[name-defined]
        self.scheme_handler = EpubUrlSchemeHandler(self.model.book, self)
        self.profile.installUrlSchemeHandler(b"epub", self.scheme_handler)
        page = QWebEnginePage(self.profile, self.web_view)  # type: ignore[name-defined]
        self._harden_page(page)
        if hasattr(page, "scrollPositionChanged"):
            page.scrollPositionChanged.connect(self._on_web_scroll_changed)
        self.web_view.setPage(page)

        if not self._load_finished_connected:
            self.web_view.loadFinished.connect(self._apply_styles)
            self._load_finished_connected = True

        for old_obj in (old_page, old_handler, old_profile):
            if old_obj is not None and old_obj is not page:
                try:
                    old_obj.deleteLater()
                except RuntimeError:
                    pass

        self._populate_toc(self.model.toc, self.toc_model.invisibleRootItem())

        total_pages = self.model.total_pages
        self.page_slider.blockSignals(True)
        self.page_spinbox.blockSignals(True)
        if total_pages > 0:
            self.page_slider.setMaximum(total_pages)
            self.page_spinbox.setMaximum(total_pages)
            self.page_total_lbl.setText(f"/ {total_pages}")
        else:
            self.page_slider.setMaximum(1)
            self.page_spinbox.setMaximum(1)
            self.page_total_lbl.setText("/ 0")
        self.page_slider.blockSignals(False)
        self.page_spinbox.blockSignals(False)
        self.bottom_widget.do_layout()

        self._restore_progress()
        if self.model.spine:
            self._current_chapter_index = max(0, min(self._current_chapter_index, len(self.model.spine) - 1))
        self._load_chapter(self._current_chapter_index, self._pending_scroll_y)
        self._update_status()

    def cleanup(self) -> None:
        """Save reading progress and release Qt resources."""
        self._book_job.cancel()
        if WEBENGINE_AVAILABLE:
            self._save_current_progress_sync()
            if hasattr(self, "toc_model"):
                self.toc_model.clear()
            if getattr(self, "_searcher", None) is not None:
                self._searcher.reset()
            if hasattr(self, "web_view"):
                stop_fn = getattr(self.web_view, "stop", None)
                if callable(stop_fn):
                    stop_fn()
                set_html_fn = getattr(self.web_view, "setHtml", None)
                if callable(set_html_fn):
                    set_html_fn("")
                old_page = self.web_view.page()
                profile = getattr(self, "profile", None)
                scheme_handler = getattr(self, "scheme_handler", None)
                if profile is not None:
                    try:
                        self.web_view.setPage(QWebEnginePage(self.web_view))  # type: ignore[name-defined]
                    except TypeError:
                        pass
                    if old_page is not None and old_page is not self.web_view.page():
                        old_page.deleteLater()
                    if scheme_handler is not None:
                        remove_handler = getattr(profile, "removeUrlSchemeHandler", None)
                        if callable(remove_handler):
                            try:
                                remove_handler(scheme_handler)
                            except RuntimeError:
                                pass
                        scheme_handler.deleteLater()
                        self.scheme_handler = None
                    clear_cache = getattr(profile, "clearHttpCache", None)
                    if callable(clear_cache):
                        try:
                            clear_cache()
                        except RuntimeError:
                            pass
                    profile.deleteLater()
                    self.profile = None
        if hasattr(self, "model"):
            self.model.clear()
        super().cleanup()

    # -----------------------------------------------------------------------
    # TOC helpers
    # -----------------------------------------------------------------------

    def _toc_activated(self, index: object) -> None:  # type: ignore[override]
        item = self.toc_model.itemFromIndex(index)  # type: ignore[arg-type]
        if item is None:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        href = entry.href if isinstance(entry, TocEntry) else entry
        if isinstance(href, str):
            chap_idx = self.model._get_index(href)
            if chap_idx >= 0:
                self._load_chapter(chap_idx, full_href=href)

    # -----------------------------------------------------------------------
    # Navigation
    # -----------------------------------------------------------------------

    def _nav_prev(self) -> None:
        if self._current_chapter_index > 0:
            self._load_chapter(self._current_chapter_index - 1)

    def _nav_next(self) -> None:
        if self._current_chapter_index < len(self.model.spine) - 1:
            self._load_chapter(self._current_chapter_index + 1)

    def _load_chapter(self, index: int, scroll_y: int = 0, full_href: str | None = None, scroll_percent: float = 0.0) -> None:
        """Navigate the web view to the chapter at *index*.

        Only navigates to linear spine items (non-linear items are skipped so
        that footnote-only pages don't appear as regular chapters).

        Args:
            index: Index into :attr:`_EpubModel.spine`.
            scroll_y: Vertical scroll position to restore after the page loads.
            full_href: The full href including any `#fragment` anchor, if available.
            scroll_percent: The vertical scroll percentage to restore after the page loads.
        """
        if not (0 <= index < len(self.model.spine)):
            return
        self._current_chapter_index = index
        self._pending_scroll_y = scroll_y
        self._pending_scroll_percent = scroll_percent
        self._current_page = self.model.chapter_to_page(index, scroll_percent)
        
        chapter = self.model.spine[index]
        chapter_path = resolve_epub_href(chapter.href)[0]
        path, fragment = chapter_path, ""
        if full_href:
            _resolved, fragment = resolve_epub_href(full_href)
        url = QUrl()
        url.setScheme("epub")
        url.setHost("book")
        url.setPath("/" + path)
        if fragment:
            url.setFragment(fragment)
        self.web_view.setUrl(url)
        self._update_status()

    # -----------------------------------------------------------------------
    # Styling / theming
    # -----------------------------------------------------------------------

    def _apply_styles(self, ok: bool) -> None:
        """Inject reader theme, typography CSS, and scroll-restore after page load.

        Connected to ``QWebEngineView.loadFinished``.
        """
        if not ok:
            return

        palette = self._current_palette()
        css = build_epub_reader_css(
            palette,
            font_size_pt=self._font_size_pt,
            font_css=self._current_font_css(),
            line_height=self._line_height,
            max_width_px=self._column_width_px,
        )
        escaped_css = css.replace("\\", "\\\\").replace("'", "\\'")
        js_parts: list[str] = [
            "(function(){"
            "  var s = document.getElementById('atb-epub-reader-style');"
            "  if (!s) {"
            "    s = document.createElement('style');"
            "    s.id = 'atb-epub-reader-style';"
            "    document.head.appendChild(s);"
            "  }"
            f"  s.textContent = '{escaped_css}';"
            "})()"
        ]

        if self._pending_scroll_y > 0:
            js_parts.append(f"window.scrollTo(0, {self._pending_scroll_y});")
            self._pending_scroll_y = 0
        elif self._pending_scroll_percent > 0:
            js_parts.append(f"window.scrollTo(0, Math.max(0, document.body.scrollHeight - window.innerHeight) * {self._pending_scroll_percent});")
            self._pending_scroll_percent = 0.0

        page = self.web_view.page()
        if hasattr(page, "setBackgroundColor"):
            page.setBackgroundColor(QColor(palette.bg))
        page.runJavaScript(" ".join(js_parts), QWebEngineScript.ScriptWorldId.ApplicationWorld)
        if self._pending_search_query:
            q = self._pending_search_query
            self._pending_search_query = ""
            self.web_view.findText(q)
        self.chapter_loaded.emit(self._current_chapter_index)

    def _adjust_font(self, delta: int) -> None:
        """Change font size by *delta* pt, clamped to [10, 28]."""
        self._font_size_pt = max(10, min(28, self._font_size_pt + delta))
        self._apply_styles(True)

    def _toggle_theme(self) -> None:
        """Toggle between light and dark reading mode."""
        self.set_reader_theme("dark" if self.theme_btn.isChecked() else "light")

    def _refresh_theme(self) -> None:
        if self._is_loaded and self.model.spine and hasattr(self, "web_view") and self.web_view.page():
            self._apply_styles(True)

    # -----------------------------------------------------------------------
    # Cross-chapter search
    # -----------------------------------------------------------------------

    def _step_search(self, *, forward: bool) -> None:
        text = self.search_input.text().strip()
        if not text:
            self.search_count_lbl.setText("")
            return
        if not self.model.spine or self._searcher is None:
            self.web_view.findText(text)
            return
        match = self._searcher.step(text, forward=forward)
        total = len(self._searcher.matches)
        if match is None:
            self.search_count_lbl.setText(tr("No matches"))
            return
        idx = self._searcher.current_index + 1
        self.search_count_lbl.setText(f"{idx}/{total}")
        if match.chapter_index != self._current_chapter_index:
            self._pending_search_query = text
            self._load_chapter(match.chapter_index)
        else:
            self.web_view.findText(text)

    def _find_next(self) -> None:
        self._step_search(forward=True)

    def _find_prev(self) -> None:
        self._step_search(forward=False)

    def _on_page_jumped(self, value: int) -> None:
        """Called when slider or spinbox is used to jump to an estimated page."""
        idx, pct = self.model.page_to_chapter(value)
        self._load_chapter(idx, scroll_percent=pct)

    # -----------------------------------------------------------------------
    # Status bar
    # -----------------------------------------------------------------------

    def _update_status(self) -> None:
        m = self.model.metadata
        text = f"{m.author} · {m.publish_date}"
        self.status_lbl.setText(text)
        self.status_lbl.setToolTip(f"{m.title} ({m.language})")

        curr = self._current_page
        self.page_slider.blockSignals(True)
        self.page_spinbox.blockSignals(True)
        self.page_slider.setValue(curr)
        self.page_spinbox.setValue(curr)
        self.page_slider.blockSignals(False)
        self.page_spinbox.blockSignals(False)

    # -----------------------------------------------------------------------
    # Progress persistence
    # -----------------------------------------------------------------------

    def _get_progress_key(self) -> str:
        """Return a Config key derived from a SHA-256 hash of the file path."""
        return f"epub_progress_{hashlib.sha256(self.filepath.encode('utf-8')).hexdigest()}"

    def _restore_progress(self) -> None:
        """Read saved chapter index and scroll position from Config."""
        key = self._get_progress_key()
        saved: dict = Config().get("viewer", key, default={})  # type: ignore[assignment]
        if isinstance(saved, dict) and saved:
            self._current_chapter_index = int(saved.get("chapter", 0))
            self._pending_scroll_y = int(saved.get("scroll_y", 0))


# ---------------------------------------------------------------------------
# Fallback reader & panel factory
# ---------------------------------------------------------------------------

class EpubTextBrowser(QTextBrowser):
    """A QTextBrowser subclass that serves local EPUB resources (images, css) directly from the _EpubModel."""

    def __init__(self, model: _EpubModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model

    #: Book item the current chapter came from; relative resources resolve against it.
    base_href: str = ""

    def loadResource(self, type_: int, name: QUrl) -> Any:
        if type_ in (QTextDocument.ResourceType.ImageResource,
                     QTextDocument.ResourceType.StyleSheetResource):
            href = name.toString(QUrl.ComponentFormattingOption.FullyEncoded) if name.isRelative() \
                else name.path(QUrl.ComponentFormattingOption.FullyEncoded)
            item = self.model.item_for_href(href, "" if not name.isRelative() else self.base_href)
            try:
                content = item.get_content() if item is not None else None
            except (epub.EpubError, OSError):  # one damaged picture must not stop the chapter
                content = None
            if content:
                if type_ == QTextDocument.ResourceType.ImageResource:
                    img = QImage.fromData(content)
                    if img.isNull():
                        return QImage()
                    max_width = self.viewport().width() - 40
                    if max_width > 0 and img.width() > max_width:
                        img = img.scaledToWidth(max_width, Qt.TransformationMode.SmoothTransformation)
                    return img
                return content.decode("utf-8", errors="replace")
        return super().loadResource(type_, name)


class SimpleEpubPanel(_EpubReaderBase):
    """Fallback EPUB reader panel when PySide6-WebEngine is not available."""

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".epub", ".fb2"})
    REQUIRED_PACKAGES: list[str] = []

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self.filepath: str = ""
        self._is_loaded = False
        self._current_chapter_index: int = -1
        self._pending_scroll_value: int = 0
        self._pending_scroll_percent: float = 0.0
        self._pending_fragment: str = ""
        self._current_page: int = 1
        self._font_size_pt: int = 16
        self._dark_mode: bool = False
        self._load_error: str = ""
        self._current_raw_html: str = ""
        self._chapter_generation: int = 0
        self._chapter_jobs: dict[int, Any] = {}
        self.async_chapter_load: bool = True
        self._init_reader_state()
        self._init_theme_sync()

        self.model = _EpubModel()
        self._searcher = EpubBookSearcher(self.model)

        # Build Toolbar
        self._main_layout.addWidget(
            self._build_reader_toolbar(on_prev=self._prev_chapter, on_next=self._next_chapter)
        )
        self._init_error_banner(self._main_layout)
        self._toolbar_overflow = OverflowController(self._toolbar)
        
        # Splitter: TOC | TextBrowser
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.toc_view = QTreeView(self.splitter)
        self.toc_view.setHeaderHidden(True)
        self.toc_view.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)
        self.toc_view.setMinimumWidth(120)
        self.toc_model = QStandardItemModel()
        self.toc_view.setModel(self.toc_model)
        self.toc_view.activated.connect(self._toc_activated)
        
        self.text_browser = EpubTextBrowser(self.model, self.splitter)
        self.text_browser.setOpenLinks(False)
        self.text_browser.anchorClicked.connect(self._anchor_clicked)
        
        self.splitter.addWidget(self.toc_view)
        self.splitter.addWidget(self.text_browser)
        self.splitter.setSizes([220, 780])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self._main_layout.addWidget(self.splitter, stretch=1)
        
        # Bottom Bar
        self.bottom_widget = CenteredFooterBar(self)
        self.bottom_widget.setObjectName("SimpleEpubFooter")

        self.status_lbl = QLabel(self.bottom_widget)
        self.bottom_widget.left_layout.addWidget(self.status_lbl)

        self.page_slider = QSlider(Qt.Orientation.Horizontal, self.bottom_widget)
        self.page_slider.setMinimum(1)
        self.page_slider.setMinimumWidth(150)
        self.page_slider.setTracking(False)
        self.page_slider.valueChanged.connect(self._on_page_jumped)

        self.page_spinbox = QSpinBox(self.bottom_widget)
        self.page_spinbox.setMinimum(1)
        self.page_spinbox.setKeyboardTracking(False)
        self.page_spinbox.valueChanged.connect(self._on_page_jumped)

        self.page_total_lbl = QLabel("/ 0", self.bottom_widget)

        self.bottom_widget.center_layout.addWidget(self.page_spinbox)
        self.bottom_widget.center_layout.addWidget(self.page_total_lbl)

        self.bottom_widget.right_layout.addWidget(self.page_slider)

        self._main_layout.addWidget(self.bottom_widget)

    @property
    def is_loading(self) -> bool:
        return self._book_job.is_running or self._chapter_generation in self._chapter_jobs

    def _save_current_progress(self) -> None:
        """Persist reading position for the currently loaded book, if any."""
        if (
            not self._is_loaded
            or not self.filepath
            or self._current_chapter_index < 0
        ):
            return
        key = self._get_progress_key()
        Config().set(
            "viewer",
            key,
            {
                "chapter": self._current_chapter_index,
                "chapter_index": self._current_chapter_index,
                "scroll_y": self.text_browser.verticalScrollBar().value(),
            },
        )

    def load(self, filepath: str) -> None:
        self._save_current_progress()
        self.toc_model.clear()
        self.text_browser.clear()

        self._is_loaded = True
        self.filepath = filepath
        self._current_chapter_index = 0
        self._pending_scroll_value = 0
        self._pending_scroll_percent = 0.0
        self._current_page = 1

        self._read_book(filepath)

    def _show_book(self, filepath: str, book: Optional[epub.EpubBook] = None) -> None:
        try:
            self.model.load(filepath, book)
        except Exception as exc:
            self._on_book_error(exc)
            return
        self._is_loaded = True
        self._hide_load_error()
        if self._searcher is not None:
            self._searcher.reset()
        self.search_count_lbl.setText("")

        self._populate_toc(self.model.toc, self.toc_model.invisibleRootItem())

        total_pages = self.model.total_pages
        self.page_slider.blockSignals(True)
        self.page_spinbox.blockSignals(True)
        if total_pages > 0:
            self.page_slider.setMaximum(total_pages)
            self.page_spinbox.setMaximum(total_pages)
            self.page_total_lbl.setText(f"/ {total_pages}")
        else:
            self.page_slider.setMaximum(1)
            self.page_spinbox.setMaximum(1)
            self.page_total_lbl.setText("/ 0")
        self.page_slider.blockSignals(False)
        self.page_spinbox.blockSignals(False)
        self.bottom_widget.do_layout()

        self._restore_progress()
        if self.model.spine:
            self._current_chapter_index = max(0, min(self._current_chapter_index, len(self.model.spine) - 1))
        self._load_chapter(self._current_chapter_index, scroll_value=self._pending_scroll_value)
        self._apply_styles()

    def _toc_activated(self, index: Any) -> None:
        item = self.toc_model.itemFromIndex(index)
        if item:
            entry: TocEntry = item.data(Qt.ItemDataRole.UserRole)
            if entry and entry.chapter_index >= 0:
                self._load_chapter(entry.chapter_index, full_href=entry.href)

    def _prev_chapter(self) -> None:
        if self._current_chapter_index > 0:
            self._load_chapter(self._current_chapter_index - 1)

    def _next_chapter(self) -> None:
        if self._current_chapter_index < len(self.model.spine) - 1:
            self._load_chapter(self._current_chapter_index + 1)

    def _on_page_jumped(self, value: int) -> None:
        idx, pct = self.model.page_to_chapter(value)
        self._load_chapter(idx, scroll_percent=pct)

    def _anchor_clicked(self, url: QUrl) -> None:
        scheme = url.scheme()
        if scheme in ("http", "https", "mailto"):
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)
            return

        href = url.toString(QUrl.ComponentFormattingOption.FullyEncoded)
        base = self.text_browser.base_href if url.isRelative() else ""
        if url.scheme() == "epub":
            href, base = url.path(QUrl.ComponentFormattingOption.FullyEncoded), ""
        path, fragment = resolve_epub_href(href, base)
        if path == self.text_browser.base_href and fragment:
            self.text_browser.scrollToAnchor(fragment)
            return
        index = self.model.spine_index_for(path)
        if index >= 0:
            target = f"{path}#{fragment}" if fragment else path
            self._load_chapter(index, full_href=target)

    def _update_status(self) -> None:
        m = self.model.metadata
        text = f"{m.author} · {m.publish_date}"
        self.status_lbl.setText(text)
        self.status_lbl.setToolTip(f"{m.title} ({m.language})")

        curr = self._current_page
        self.page_slider.blockSignals(True)
        self.page_spinbox.blockSignals(True)
        self.page_slider.setValue(curr)
        self.page_spinbox.setValue(curr)
        self.page_slider.blockSignals(False)
        self.page_spinbox.blockSignals(False)

    def _load_chapter(
        self,
        index: int,
        scroll_value: int = 0,
        full_href: str | None = None,
        scroll_percent: float = 0.0,
        *,
        async_load: Optional[bool] = None,
    ) -> None:
        if not (0 <= index < len(self.model.spine)):
            return

        self._chapter_generation += 1
        gen = self._chapter_generation
        self._current_chapter_index = index
        self._pending_scroll_value = scroll_value
        self._pending_scroll_percent = scroll_percent
        self._pending_fragment = QUrl(full_href).fragment() if full_href and QUrl(full_href).hasFragment() else ""
        self._current_page = self.model.chapter_to_page(index, scroll_percent)

        chapter = self.model.spine[index]
        # Base URL first: setHtml() resolves relative <img>/<link> against it.
        self.text_browser.base_href = resolve_epub_href(chapter.href)[0]
        self.text_browser.document().setBaseUrl(QUrl(f"epub:///{self.text_browser.base_href}"))

        use_async = (
            async_load
            if async_load is not None
            else (self.async_chapter_load and not chapter.is_loaded)
        )
        if use_async:
            self.text_browser.setPlainText(tr("Loading chapter…"))
            runnable = ChapterLoadRunnable(gen, index, lambda ch=chapter: ch.content_html)
            runnable.signals.loaded.connect(
                self._on_chapter_loaded, Qt.ConnectionType.QueuedConnection
            )
            self._chapter_jobs[gen] = runnable.signals
            QThreadPool.globalInstance().start(runnable)
            self._update_status()
            return

        try:
            html_content = chapter.content_html.decode("utf-8", errors="replace")
        except (epub.EpubError, OSError) as exc:
            self._show_load_error(exc)
            return
        self._render_chapter_html(index, html_content)

    def _on_chapter_loaded(
        self,
        generation: int,
        index: int,
        html_text: object,
        error: object,
    ) -> None:
        self._chapter_jobs.pop(generation, None)
        if generation != self._chapter_generation or not self._is_loaded:
            return
        if error is not None or not isinstance(html_text, str):
            self._show_load_error(RuntimeError(str(error or tr("Unable to load chapter."))))
            return
        self._render_chapter_html(index, html_text)

    def _render_chapter_html(self, index: int, html_content: str) -> None:
        self._current_raw_html = html_content
        palette = self._current_palette()
        wrapped = wrap_simple_chapter_html(
            html_content,
            palette,
            font_size_pt=self._font_size_pt,
            font_css=self._current_font_css(),
            line_height=self._line_height,
            max_width_px=self._column_width_px,
        )
        self.text_browser.setHtml(wrapped)
        self._apply_styles(rerender=False)

        # Handle scrolling
        sb = self.text_browser.verticalScrollBar()
        if self._pending_scroll_value > 0:
            sb.setValue(self._pending_scroll_value)
            self._pending_scroll_value = 0
        elif self._pending_scroll_percent > 0:
            sb.setValue(int(sb.maximum() * self._pending_scroll_percent))
            self._pending_scroll_percent = 0.0

        if self._pending_fragment:
            frag = self._pending_fragment
            self._pending_fragment = ""
            self.text_browser.scrollToAnchor(frag)

        if self._pending_search_query:
            q = self._pending_search_query
            occ = self._pending_search_occurrence
            self._pending_search_query = ""
            self._pending_search_occurrence = -1
            self._highlight_search_occurrence(q, occ)

        self._update_status()
        self.chapter_loaded.emit(index)
        self._prefetch_chapter(index + 1)

    def _prefetch_chapter(self, index: int) -> None:
        """Read the next chapter in the background, so turning to it is immediate."""
        if not self.async_chapter_load or not (0 <= index < len(self.model.spine)):
            return
        chapter = self.model.spine[index]
        if not chapter.is_loaded:
            runnable = ChapterLoadRunnable(-1, index, lambda: chapter.content_html)
            QThreadPool.globalInstance().start(runnable, -1)

    def _scroll_fraction(self) -> float:
        bar = self.text_browser.verticalScrollBar()
        return bar.value() / bar.maximum() if bar.maximum() > 0 else 0.0

    # Extras
    def _apply_styles(self, *, rerender: bool = True) -> None:
        doc = self.text_browser.document()
        font = doc.defaultFont()
        font.setPointSize(self._font_size_pt)
        doc.setDefaultFont(font)

        palette = self._current_palette()
        # Apply horizontal padding when a narrow/medium/wide column max-width is selected
        vp_w = self.text_browser.viewport().width() if self.text_browser.viewport() else 0
        if self._column_width_px > 0 and vp_w > self._column_width_px + 32:
            h_pad = max(16, (vp_w - self._column_width_px) // 2)
        else:
            h_pad = 16
        self.text_browser.setStyleSheet(
            f"background-color: {palette.bg}; color: {palette.fg}; "
            f"padding-left: {h_pad}px; padding-right: {h_pad}px;"
        )
        if rerender and self._current_raw_html:
            sb = self.text_browser.verticalScrollBar()
            prev_scroll = sb.value()
            wrapped = wrap_simple_chapter_html(
                self._current_raw_html,
                palette,
                font_size_pt=self._font_size_pt,
                font_css=self._current_font_css(),
                line_height=self._line_height,
                max_width_px=self._column_width_px,
            )
            self.text_browser.setHtml(wrapped)
            sb.setValue(prev_scroll)

    def _adjust_font(self, delta: int) -> None:
        self._font_size_pt = max(10, min(28, self._font_size_pt + delta))
        self._apply_styles()

    def _toggle_theme(self) -> None:
        self.set_reader_theme("dark" if self.theme_btn.isChecked() else "light")

    def _refresh_theme(self) -> None:
        if hasattr(self, "text_browser"):
            self._apply_styles()

    def _highlight_search_occurrence(self, query: str, occurrence_in_chapter: int) -> bool:
        cursor = self.text_browser.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.text_browser.setTextCursor(cursor)
        found = False
        steps = max(1, occurrence_in_chapter + 1)
        for _ in range(steps):
            found = self.text_browser.find(query)
            if not found:
                break
        return found

    def _step_search(self, *, forward: bool) -> None:
        text = self.search_input.text()
        if not text:
            self.search_count_lbl.setText("")
            return
        if not self.model.spine or self._searcher is None:
            flags = QTextDocument.FindFlag(0) if forward else QTextDocument.FindFlag.FindBackward
            found = self.text_browser.find(text) if forward else self.text_browser.find(text, flags)
            if not found:
                cursor = self.text_browser.textCursor()
                op = QTextCursor.MoveOperation.Start if forward else QTextCursor.MoveOperation.End
                cursor.movePosition(op)
                self.text_browser.setTextCursor(cursor)
                if forward:
                    self.text_browser.find(text)
                else:
                    self.text_browser.find(text, flags)
            return

        match = self._searcher.step(text, forward=forward)
        total = len(self._searcher.matches)
        if match is None:
            self.search_count_lbl.setText(tr("No matches"))
            return
        idx = self._searcher.current_index + 1
        self.search_count_lbl.setText(f"{idx}/{total}")
        if match.chapter_index != self._current_chapter_index:
            self._pending_search_query = text
            self._pending_search_occurrence = match.occurrence_in_chapter
            self._load_chapter(match.chapter_index, async_load=False)
        else:
            self._highlight_search_occurrence(text, match.occurrence_in_chapter)

    def _find_next(self) -> None:
        self._step_search(forward=True)

    def _find_prev(self) -> None:
        self._step_search(forward=False)

    def _get_progress_key(self) -> str:
        return f"epub_progress_{hashlib.sha256(self.filepath.encode('utf-8')).hexdigest()}"

    def _restore_progress(self) -> None:
        if not self.filepath:
            return
        key = self._get_progress_key()
        saved: dict = Config().get("viewer", key, default={})  # type: ignore
        if isinstance(saved, dict) and saved:
            self._current_chapter_index = int(saved.get("chapter", saved.get("chapter_index", 0)))
            self._pending_scroll_value = int(saved.get("scroll_y", saved.get("scroll_value", 0)))

    def cleanup(self) -> None:
        self._book_job.cancel()
        self._chapter_generation += 1
        self._chapter_jobs.clear()
        self._current_raw_html = ""
        if self._is_loaded:
            self._save_current_progress()
        self.text_browser.clear()
        self.toc_model.clear()
        if self._searcher is not None:
            self._searcher.reset()
        self.model.clear()
        super().cleanup()


def get_epub_panel_class() -> type[BaseViewerPanel]:
    """Return EpubPanel if PySide6-WebEngine is available, else SimpleEpubPanel.
    Can be overridden via config 'viewer.force_epub_reader' ('webengine' or 'simple').
    """
    from atbcmder.core.config import Config
    force_reader = Config().get("viewer", "force_epub_reader", default=None)
    
    if force_reader == "simple":
        return SimpleEpubPanel
    elif force_reader == "webengine":
        return EpubPanel

    if WEBENGINE_AVAILABLE:
        return EpubPanel
    return SimpleEpubPanel
