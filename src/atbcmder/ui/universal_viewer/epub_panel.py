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

import hashlib
import os
from dataclasses import dataclass, field
from typing import Any
from PySide6.QtCore import Qt, QUrl, QBuffer, QIODevice, QByteArray
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeView,
    QPushButton, QLineEdit, QLabel, QFrame, QSlider, QSpinBox,
    QTextBrowser
)
from PySide6.QtGui import QIcon, QImage, QStandardItemModel, QStandardItem, QTextDocument
from ..overflow_toolbar import OverflowController
from ..utils import lucide_icon
from .base_panel import BaseViewerPanel
from .epub_scheme import resolve_epub_href, webengine_enabled
from .footer_bar import CenteredFooterBar
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.config import Config
from atbcmder.core.theme_metrics import insets, space

try:
    from ebooklib import epub
    EBOOK_AVAILABLE = True
except ImportError:
    EBOOK_AVAILABLE = False

def _detect_webengine_available() -> bool:
    return webengine_enabled()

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
        self.chapter_page_starts: list[int] = []
        self.total_pages: int = 0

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
        self.chapter_page_starts = []
        self.total_pages = 0

        for item_id, _linear in self.book.spine:
            item = self.book.get_item_with_id(item_id)
            if item is None:
                continue
            content_bytes = item.get_content()
            chapter = Chapter(
                title=item.title or "",
                href=item.file_name,
                content_html=content_bytes,
                media_type=item.media_type,
            )
            idx = len(self.spine)
            self.spine.append(chapter)
            self._href_to_index[resolve_epub_href(item.file_name)[0]] = idx
            
            text_len = len(content_bytes)
            pages = max(1, text_len // 2000)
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

    def _get_index(self, href: str, base_href: str = "") -> int:
        """Return the spine index for *href* (fragment stripped, path normalised).

        TOC entries are tried relative to the package root and, failing that,
        relative to the navigation document (EPUB 3 nav hrefs are relative to it).
        """
        for base in (base_href, "", self._nav_base()):
            path, _fragment = resolve_epub_href(href, base)
            if path in self._href_to_index:
                return self._href_to_index[path]
        return -1

    def _nav_base(self) -> str:
        if self.book is None:
            return ""
        for item in self.book.get_items():
            name = getattr(item, "file_name", "") or ""
            if name.endswith((".ncx", "nav.xhtml", "nav.html", "toc.xhtml")):
                return name
        return ""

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
        CSS, fonts, etc.) and serves them from the in-memory EPUB archive via
        ``ebooklib``.

        Usage::

            handler = EpubUrlSchemeHandler(book, parent=profile)
            profile.installUrlSchemeHandler(b"epub", handler)

        Args:
            book: An ``ebooklib.epub.EpubBook`` object (already loaded).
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
            if item is not None:
                buf = QBuffer(job)
                buf.setData(QByteArray(item.get_content()))
                buf.open(QIODevice.OpenModeFlag.ReadOnly)
                job.reply((item.media_type or "application/octet-stream").encode("utf-8"), buf)
            else:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)


# ---------------------------------------------------------------------------
# EpubPanel — full viewer UI  (only fully functional when EBOOK_AVAILABLE)
# ---------------------------------------------------------------------------

class _EpubReaderBase(BaseViewerPanel):
    """Behaviour shared by the WebEngine and QTextBrowser EPUB readers.

    Provides the inline load-error banner (instead of a blocking dialog),
    night mode that follows the app theme, the table-of-contents filler and
    the translated toolbar strings.
    """

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".epub"})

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

    def _show_load_error(self, exc: Exception) -> None:
        self._load_error = str(exc)
        self.error_label.setText(safe_tr("Failed to load EPUB:\n%s", self._load_error))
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
        self._set_dark_mode(_app_is_dark())

    def _set_dark_mode(self, dark: bool) -> None:
        self._dark_mode = dark
        button = getattr(self, "theme_btn", None)
        if button is not None:
            button.blockSignals(True)
            button.setChecked(dark)
            button.blockSignals(False)
            button.setText("☀️" if dark else "🌙")
        self._refresh_theme()

    def _refresh_theme(self) -> None:
        """Re-render with the current ``_dark_mode`` (overridden per reader)."""

    def _populate_toc(self, entries: list[TocEntry], parent_item: QStandardItem) -> None:
        for entry in entries:
            item = QStandardItem(entry.title)
            item.setEditable(False)
            item.setData(entry, Qt.ItemDataRole.UserRole)
            parent_item.appendRow(item)
            if entry.children:
                self._populate_toc(entry.children, item)

    def retranslate_ui(self) -> None:
        """Re-apply localized tooltips and search placeholder."""
        for name, text in (
            ("prev_btn", tr("Previous chapter")),
            ("next_btn", tr("Next chapter")),
            ("zoom_out_btn", tr("Decrease font size")),
            ("zoom_in_btn", tr("Increase font size")),
            ("theme_btn", tr("Toggle night mode")),
        ):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setToolTip(text)
        if hasattr(self, "search_input"):
            self.search_input.setPlaceholderText(tr("Search…"))
        if getattr(self, "_load_error", ""):
            self.error_label.setText(safe_tr("Failed to load EPUB:\n%s", self._load_error))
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

    When *ebooklib* and *PySide6-WebEngine* are available, renders a full
    reader with a TOC tree, paginated chapter navigation, font-size controls,
    night-mode toggle, in-page search, and persistent reading progress.

    When the optional dependencies are missing, displays a plain installation
    hint instead.
    """

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".epub"})
    REQUIRED_PACKAGES: list[str] = ["ebooklib", "PySide6-WebEngine"]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self.model: _EpubModel = _EpubModel()
        self._current_chapter_index: int = 0
        self._dark_mode: bool = False
        self._load_error: str = ""
        self._init_theme_sync()
        self._font_size_pt: int = 16
        self._pending_scroll_y: int = 0
        self._pending_scroll_percent: float = 0.0
        self._current_page: int = 1
        self._current_scroll_y: int = 0
        self._load_finished_connected: bool = False
        self.filepath: str = ""

        if not EBOOK_AVAILABLE or not WEBENGINE_AVAILABLE:
            hint = QLabel(
                tr(
                    "ebooklib or PySide6-WebEngine is not available.\n"
                    "Install them to enable EPUB support:\n"
                    "  pip install ebooklib PySide6-WebEngine"
                )
            )
            hint.setWordWrap(True)
            self._main_layout.addWidget(hint)
            return

        # ── Toolbar ──────────────────────────────────────────────────────────
        self._toolbar = QWidget(self)
        tb = QHBoxLayout(self._toolbar)
        tb.setContentsMargins(*insets("xs"))
        tb.setSpacing(space("xs"))

        self.prev_btn = QPushButton("")
        self.prev_btn.setIcon(lucide_icon("chevron-left", 16) or QIcon())
        self.prev_btn.setToolTip(tr("Previous chapter"))
        self.prev_btn.clicked.connect(self._nav_prev)

        self.next_btn = QPushButton("")
        self.next_btn.setIcon(lucide_icon("chevron-right", 16) or QIcon())
        self.next_btn.setToolTip(tr("Next chapter"))
        self.next_btn.clicked.connect(self._nav_next)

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

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("Search…"))
        self.search_input.setMaximumWidth(200)
        self.search_input.returnPressed.connect(self._find_next)

        tb.addWidget(self.prev_btn)
        tb.addWidget(self.next_btn)
        tb.addSpacing(8)
        tb.addWidget(self.zoom_out_btn)
        tb.addWidget(self.zoom_in_btn)
        tb.addWidget(self.theme_btn)
        tb.addStretch()
        tb.addWidget(self.search_input)

        self._main_layout.addWidget(self._toolbar)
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

        # QWebEngineView is defined only when EBOOK_AVAILABLE; we can reference
        # the name because this branch is only reached in that case.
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
        if EBOOK_AVAILABLE and WEBENGINE_AVAILABLE:
            self._save_current_progress_sync()
            self.toc_model.clear()

        self._is_loaded = True
        self.filepath = filepath
        self._current_chapter_index = 0
        self._pending_scroll_y = 0
        self._pending_scroll_percent = 0.0
        self._current_page = 1
        self._current_scroll_y = 0

        if not EBOOK_AVAILABLE or not WEBENGINE_AVAILABLE:
            return

        try:
            self.model.load(filepath)
        except Exception as exc:
            self._is_loaded = False
            self.status_lbl.setText("")
            self.page_total_lbl.setText("/ 0")
            self._show_load_error(exc)
            return
        self._hide_load_error()

        # Each profile is isolated per book so that resources don't bleed
        # across files opened in the same session.
        old_page = self.web_view.page()
        old_profile = getattr(self, "profile", None)
        old_handler = getattr(self, "scheme_handler", None)

        self.profile = QWebEngineProfile(self)  # type: ignore[name-defined]
        self.scheme_handler = EpubUrlSchemeHandler(self.model.book, self)
        self.profile.installUrlSchemeHandler(b"epub", self.scheme_handler)
        page = QWebEnginePage(self.profile, self.web_view)  # type: ignore[name-defined]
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
        if EBOOK_AVAILABLE and WEBENGINE_AVAILABLE:
            self._save_current_progress_sync()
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
        """Inject font-size, dark-mode CSS, and scroll-restore after page load.

        Connected to ``QWebEngineView.loadFinished``.
        """
        if not ok:
            return

        js_parts: list[str] = [
            f"document.body.style.fontSize = '{self._font_size_pt}pt';"
        ]

        if self._dark_mode:
            js_parts.append(
                "(function(){"
                "  var s = document.getElementById('atb-epub-dark-style');"
                "  if (!s) {"
                "    s = document.createElement('style');"
                "    s.id = 'atb-epub-dark-style';"
                "    document.head.appendChild(s);"
                "  }"
                "  s.innerHTML = 'body { background-color: #1e1e1e !important;"
                " color: #d4d4d4 !important; } a { color: #9cdcfe !important; }';"
                "})()"
            )
        else:
            js_parts.append(
                "(function(){"
                "  var s = document.getElementById('atb-epub-dark-style');"
                "  if (s && s.parentNode) { s.parentNode.removeChild(s); }"
                "})()"
            )

        if self._pending_scroll_y > 0:
            js_parts.append(f"window.scrollTo(0, {self._pending_scroll_y});")
            self._pending_scroll_y = 0
        elif self._pending_scroll_percent > 0:
            js_parts.append(f"window.scrollTo(0, Math.max(0, document.body.scrollHeight - window.innerHeight) * {self._pending_scroll_percent});")
            self._pending_scroll_percent = 0.0

        self.web_view.page().runJavaScript(" ".join(js_parts))

    def _adjust_font(self, delta: int) -> None:
        """Change font size by *delta* pt, clamped to [10, 28]."""
        self._font_size_pt = max(10, min(28, self._font_size_pt + delta))
        self._apply_styles(True)

    def _toggle_theme(self) -> None:
        """Toggle between light and dark reading mode."""
        self._set_dark_mode(self.theme_btn.isChecked())

    def _refresh_theme(self) -> None:
        # Reload the current chapter while preserving scroll position.
        if self._is_loaded and self.model.spine:
            self._load_chapter(self._current_chapter_index, scroll_y=self._current_scroll_y)

    # -----------------------------------------------------------------------
    # Search
    # -----------------------------------------------------------------------

    def _find_next(self) -> None:
        text = self.search_input.text()
        if text:
            self.web_view.findText(text)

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
            content = item.get_content() if item is not None else None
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

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".epub"})
    REQUIRED_PACKAGES: list[str] = ["ebooklib"]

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
        self._current_page: int = 1
        self._font_size_pt: int = 16
        self._dark_mode: bool = False
        self._load_error: str = ""
        self._init_theme_sync()
        
        if not EBOOK_AVAILABLE:
            lbl = QLabel(tr("Ebook support is not installed.\nInstall with: pip install ebooklib"))
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._main_layout.addWidget(lbl)
            return
            
        self.model = _EpubModel()
        
        # Build Toolbar
        self._toolbar = QWidget()
        tb = QHBoxLayout(self._toolbar)
        tb.setContentsMargins(*insets("xs"))
        tb.setSpacing(space("xs"))
        self.prev_btn = QPushButton("")
        self.prev_btn.setIcon(lucide_icon("chevron-left", 16) or QIcon())
        self.prev_btn.setToolTip(tr("Previous chapter"))
        self.prev_btn.clicked.connect(self._prev_chapter)
        self.next_btn = QPushButton("")
        self.next_btn.setIcon(lucide_icon("chevron-right", 16) or QIcon())
        self.next_btn.setToolTip(tr("Next chapter"))
        self.next_btn.clicked.connect(self._next_chapter)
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
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("Search…"))
        self.search_input.setMaximumWidth(200)
        self.search_input.returnPressed.connect(self._find_next)
        
        tb.addWidget(self.prev_btn)
        tb.addWidget(self.next_btn)
        tb.addSpacing(8)
        tb.addWidget(self.zoom_out_btn)
        tb.addWidget(self.zoom_in_btn)
        tb.addWidget(self.theme_btn)
        tb.addStretch()
        tb.addWidget(self.search_input)
        self._main_layout.addWidget(self._toolbar)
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

    def _save_current_progress(self) -> None:
        """Persist reading position for the currently loaded book, if any."""
        if (
            not self._is_loaded
            or not self.filepath
            or not EBOOK_AVAILABLE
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
        if EBOOK_AVAILABLE:
            self._save_current_progress()
            self.toc_model.clear()
            self.text_browser.clear()

        self._is_loaded = True
        self.filepath = filepath
        self._current_chapter_index = 0
        self._pending_scroll_value = 0
        self._pending_scroll_percent = 0.0
        self._current_page = 1
        if not EBOOK_AVAILABLE:
            return

        try:
            self.model.load(filepath)
        except Exception as exc:
            self._is_loaded = False
            self.status_lbl.setText("")
            self.page_total_lbl.setText("/ 0")
            self._show_load_error(exc)
            return
        self._hide_load_error()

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

    def _load_chapter(self, index: int, scroll_value: int = 0, full_href: str | None = None, scroll_percent: float = 0.0) -> None:
        if not (0 <= index < len(self.model.spine)):
            return
            
        self._current_chapter_index = index
        self._pending_scroll_value = scroll_value
        self._current_page = self.model.chapter_to_page(index, scroll_percent)
        
        chapter = self.model.spine[index]
        html_content = chapter.content_html.decode('utf-8', errors='replace')
        
        import re
        html_content = re.sub(r'\bcolor\s*=\s*["\'][^"\']*["\']', '', html_content, flags=re.IGNORECASE)
        html_content = re.sub(r'\bbgcolor\s*=\s*["\'][^"\']*["\']', '', html_content, flags=re.IGNORECASE)
        
        def strip_style_colors(match: re.Match) -> str:
            style_content = match.group(2)
            style_content = re.sub(r'\bbackground-color\s*:[^;]+;?', '', style_content, flags=re.IGNORECASE)
            style_content = re.sub(r'\bcolor\s*:[^;]+;?', '', style_content, flags=re.IGNORECASE)
            return f'{match.group(1)}{style_content}{match.group(3)}'
            
        html_content = re.sub(r'(style\s*=\s*(["\']))(.*?)(\2)', strip_style_colors, html_content, flags=re.IGNORECASE | re.DOTALL)
        
        # Base URL first: setHtml() resolves relative <img>/<link> against it.
        self.text_browser.base_href = resolve_epub_href(chapter.href)[0]
        self.text_browser.document().setBaseUrl(QUrl(f"epub:///{self.text_browser.base_href}"))
        self.text_browser.setHtml(html_content)
        self._apply_styles()
        
        # Handle scrolling
        sb = self.text_browser.verticalScrollBar()
        if self._pending_scroll_value > 0:
            sb.setValue(self._pending_scroll_value)
            self._pending_scroll_value = 0
        elif scroll_percent > 0:
            sb.setValue(int(sb.maximum() * scroll_percent))
            
        if full_href:
            url = QUrl(full_href)
            if url.hasFragment():
                self.text_browser.scrollToAnchor(url.fragment())

        self._update_status()

    # Extras
    def _apply_styles(self) -> None:
        doc = self.text_browser.document()
        font = doc.defaultFont()
        font.setPointSize(self._font_size_pt)
        doc.setDefaultFont(font)
        
        if self._dark_mode:
            self.text_browser.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4;")
        else:
            self.text_browser.setStyleSheet("background-color: #ffffff; color: #000000;")

    def _adjust_font(self, delta: int) -> None:
        self._font_size_pt = max(10, min(28, self._font_size_pt + delta))
        self._apply_styles()

    def _toggle_theme(self) -> None:
        self._set_dark_mode(self.theme_btn.isChecked())

    def _refresh_theme(self) -> None:
        if hasattr(self, "text_browser"):
            self._apply_styles()

    def _find_next(self) -> None:
        text = self.search_input.text()
        if text:
            found = self.text_browser.find(text)
            if not found:
                from PySide6.QtGui import QTextCursor
                cursor = self.text_browser.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.Start)
                self.text_browser.setTextCursor(cursor)
                self.text_browser.find(text)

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
        if not self._is_loaded or not EBOOK_AVAILABLE:
            super().cleanup()
            return
        self._save_current_progress()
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
