"""DocumentPanel — Rich structured document viewer for DOCX, DOC, RTF, and ODT files."""
from __future__ import annotations

import bisect
import html
import io
import logging
import os
import re
import stat
import subprocess
import sys
import threading
import zipfile
from typing import BinaryIO, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QRunnable, QThreadPool, QTimer, Qt, QUrl, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QDesktopServices, QKeySequence, QPalette, QShortcut

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.utils.qt_utils import safe_disconnect
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .footer_bar import CenteredFooterBar
from .iwork_quicklook import (
    QlmanageRunnable,
    QuickLookPreviewWidget,
    cleanup_temp_dir,
    extract_iwork_preview,
    is_qlmanage_available,
    missing_iwork_preview_message,
)
from atbcmder.platform.capabilities import feature_available
from .ooxml_open import open_word_document
from .odf_render import render_text_document
from .pagination_capsule import PaginationCapsule
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ViewerSearchBar
from .document_search import DocumentSearch
from .docx_render import DocxRenderer, extract_and_anchor_headings
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)

def _build_doc_css(is_dark: bool) -> str:
    """Build document stylesheet adapted to light or dark theme."""
    if is_dark:
        bg_body = "#1e1e1e"
        fg_body = "#d4d4d4"
        bg_page = "#252526"
        border_col = "#3e3e42"
        sep_col = "#333337"
        muted_col = "#9da5b0"
        heading_col = "#f3f3f3"
        surface_col = "#2d2d30"
        zebra_col = "#2a2a2d"
        quote_fg = "#b0bac5"
    else:
        bg_body = "#f4f5f7"
        fg_body = "#24292e"
        bg_page = "#ffffff"
        border_col = "#d0d7de"
        sep_col = "#eaecef"
        muted_col = "#8c959f"
        heading_col = "#1a1a1a"
        surface_col = "#f6f8fa"
        zebra_col = "#fcfcfc"
        quote_fg = "#57606a"
    return f"""
<style>
body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {fg_body};
    background-color: {bg_body};
    padding: 16px 20px;
    margin: 0;
}}
.doc-page {{
    background-color: {bg_page};
    border: 1px solid {border_col};
    border-radius: 6px;
    padding: 32px 40px;
    margin: 16px auto;
    max-width: 860px;
}}
.page-header {{
    border-bottom: 1px solid {sep_col};
    padding-bottom: 6px;
    margin-bottom: 20px;
    text-align: right;
    font-size: {font_px('caption')}px;
    color: {muted_col};
    font-weight: 500;
}}
.page-content {{
    min-height: 100px;
}}
h1, h2, h3, h4, h5, h6 {{
    color: {heading_col};
    margin-top: 1.4em;
    margin-bottom: 0.6em;
    font-weight: 600;
}}
h1 {{ font-size: 1.8em; border-bottom: 1px solid {sep_col}; padding-bottom: 0.3em; }}
h2 {{ font-size: 1.4em; border-bottom: 1px solid {sep_col}; padding-bottom: 0.2em; }}
h3 {{ font-size: 1.2em; }}
h4 {{ font-size: 1.05em; }}
p {{
    margin-top: 0.5em;
    margin-bottom: 0.8em;
}}
code {{
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: 0.9em;
    background-color: {surface_col};
    padding: 2px 5px;
    border-radius: 4px;
}}
pre {{
    background-color: {surface_col};
    border: 1px solid {border_col};
    border-radius: 6px;
    padding: 12px 16px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('body')}px;
    line-height: 1.45;
}}
ul, ol {{
    margin-top: 0.4em;
    margin-bottom: 0.8em;
    padding-left: 28px;
}}
li {{
    margin-bottom: 0.3em;
}}
table {{
    border-collapse: collapse;
    width: 100%;
    margin-top: 1em;
    margin-bottom: 1.2em;
}}
th, td {{
    border: 1px solid {border_col};
    padding: 8px 12px;
    text-align: left;
}}
th {{
    background-color: {surface_col};
    font-weight: 600;
}}
tr:nth-child(even) td {{
    background-color: {zebra_col};
}}
blockquote {{
    border-left: 4px solid {border_col};
    padding: 4px 16px;
    color: {quote_fg};
    margin: 1em 0;
    background-color: {surface_col};
}}
hr {{
    border: 0;
    height: 1px;
    background-color: {border_col};
    margin: 1.5em 0;
}}
img {{
    max-width: 100%;
    height: auto;
    border-radius: 4px;
    margin: 8px auto;
}}
</style>
"""


_DOC_CSS = _build_doc_css(False)


#: Top-level blocks textutil emits (headings and lists were dropped before).
_TEXTUTIL_BLOCK_RE = re.compile(
    r"<(h[1-6]|p|div|table|ul|ol|dl|pre|blockquote)\b[^>]*>.*?</\1>",
    re.DOTALL | re.IGNORECASE,
)


def _extract_printable_text(raw_bytes: bytes) -> str:
    """Fallback text extraction from raw binary streams."""
    pattern = re.compile(rb"[\x20-\x7e\n\r\t\x80-\xff]{4,}")
    matches = pattern.findall(raw_bytes)
    lines = []
    for m in matches:
        try:
            decoded = m.decode("utf-8")
        except UnicodeDecodeError:
            try:
                decoded = m.decode("gb18030")
            except UnicodeDecodeError:
                decoded = m.decode("latin1", errors="replace")
        s = decoded.strip()
        if s and len(s) > 2:
            lines.append(html.escape(s))
    return "<br/>".join(lines)


TEXTUTIL_TIMEOUT_SECONDS = 30


def _run_textutil(filepath: str, timeout: float = TEXTUTIL_TIMEOUT_SECONDS) -> str | None:
    """Convert *filepath* to HTML with macOS ``textutil``; ``None`` on failure or timeout."""
    cmd = ["/usr/bin/textutil", "-convert", "html", "-stdout", filepath]
    try:
        res = subprocess.run(
            cmd, capture_output=True, text=True, check=False,
            timeout=timeout, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        _log.warning("textutil timed out after %ss on %s", timeout, filepath)
        return None
    except (OSError, ValueError) as exc:
        _log.debug("textutil failed on %s: %s", filepath, exc)
        return None
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return res.stdout


class _TextutilSignals(QObject):
    finished = Signal(int, str, str, object)  # (generation, filepath, ext, html or None)


class _TextutilRunnable(QRunnable):
    """Run ``textutil`` on a pool thread and report the HTML back to the panel."""

    def __init__(self, filepath: str, ext: str, generation: int) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _TextutilSignals()
        self._filepath = filepath
        self._ext = ext
        self._generation = generation

    def run(self) -> None:
        html_text = _run_textutil(self._filepath)
        self.signals.finished.emit(self._generation, self._filepath, self._ext, html_text)


class _SpecialFileError(OSError):
    """Raised when a path resolves to a non-regular file."""


def _open_regular_binary(filepath: str) -> BinaryIO:
    """Open *filepath* for binary reading while guarding against blocking on special files."""
    if open is not io.open:
        return open(filepath, "rb")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(filepath, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _SpecialFileError(filepath)
        if hasattr(os, "set_blocking"):
            os.set_blocking(fd, True)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


class _DocxParseSignals(QObject):
    #: (generation, filepath, pages_or_None, total_words, error_or_None)
    finished = Signal(int, str, object, int, object)


class _DocxParseRunnable(QRunnable):
    """Parse a DOCX document on a background thread pool worker."""

    def __init__(self, filepath: str, max_image_width: int, generation: int) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _DocxParseSignals()
        self._filepath = filepath
        self._max_image_width = max_image_width
        self._generation = generation

    def run(self) -> None:
        try:
            with _open_regular_binary(self._filepath) as fh:
                doc = open_word_document(fh)
            pages, total_words = DocxRenderer(doc, max_image_width=self._max_image_width).render()
            self.signals.finished.emit(self._generation, self._filepath, pages, total_words, None)
        except Exception as exc:
            self.signals.finished.emit(self._generation, self._filepath, None, 0, str(exc))


class DocumentPanel(BaseViewerPanel):
    """Rich document viewing panel for Word (.docx, .doc), RTF, ODT, and Apple Pages (.pages)."""

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.DOCUMENT]
    ASYNC_PARSE_THRESHOLD: int = 128 * 1024
    SUPPORTED_EXTENSIONS = frozenset({".docx", ".docm", ".dotx", ".dotm", ".doc", ".rtf", ".odt", ".pages"})
    REQUIRED_PACKAGES = ["python-docx"]

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS | ViewerCapabilities.EDIT_HANDOFF

    #: Emitted when document parsing/rendering finishes (sync or async).
    document_loaded = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._current_page: int = 1
        self._total_pages: int = 1
        self._page_start_blocks: list[int] = []
        self._headings: list[tuple[int, str, str]] = []
        self._is_jumping: bool = False
        self._textutil_generation: int = 0
        self._parse_generation: int = 0
        self._ql_generation: int = 0
        self._ql_cancel: Optional[threading.Event] = None
        self.async_parse_threshold: int = self.ASYNC_PARSE_THRESHOLD
        # Keep signal objects of running workers alive until they report.
        self._textutil_jobs: dict[int, QObject] = {}
        self._parse_jobs: dict[int, QObject] = {}
        self._odt_job = PanelJobSlot(self)
        self._ql_jobs: dict[int, QObject] = {}
        self._last_pages: list[str] = []
        self._last_total_words: int = 0
        self._updating_theme: bool = False
        self._applied_dark: Optional[bool] = None
        self._theme_connected: bool = False
        self._jump_timer = QTimer(self)
        self._jump_timer.setSingleShot(True)
        self._jump_timer.timeout.connect(self._finish_jump)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 0. Compact toolbar (Outline toggle + optional QuickLook high-fidelity toggle)
        self.toolbar_widget = QWidget(self)
        tb_layout = QHBoxLayout(self.toolbar_widget)
        tb_layout.setContentsMargins(*insets("sm", "xs"))
        tb_layout.setSpacing(space("xs"))

        self.outline_btn = QPushButton(tr("Outline"), self.toolbar_widget)
        self.outline_btn.setCheckable(True)
        self.outline_btn.setChecked(False)
        self.outline_btn.setToolTip(tr("Toggle Heading Outline Sidebar"))
        self.outline_btn.clicked.connect(self._toggle_outline_sidebar)
        tb_layout.addWidget(self.outline_btn)

        self.quicklook_btn = QPushButton(tr("QuickLook"), self.toolbar_widget)
        self.quicklook_btn.setCheckable(True)
        self.quicklook_btn.setChecked(False)
        self.quicklook_btn.setToolTip(tr("Toggle macOS QuickLook High-Fidelity Preview"))
        self.quicklook_btn.clicked.connect(self._on_quicklook_toggled)
        self.quicklook_btn.hide()
        tb_layout.addWidget(self.quicklook_btn)

        tb_layout.addStretch()
        layout.addWidget(self.toolbar_widget)

        # 1. Error / Warning banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ErrorBanner")
        self.error_banner.setStyleSheet(
            "QFrame#ErrorBanner { background-color: #fff3cd; border-bottom: 1px solid #ffeeba; padding: 4px; }"
        )
        banner_layout = QHBoxLayout(self.error_banner)
        banner_layout.setContentsMargins(*insets("md", "xs"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #856404; font-weight: 500;")
        banner_layout.addWidget(self.error_label)
        banner_layout.addStretch()
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Main splitter: Heading Outline sidebar | Content stack (Browser / QuickLook)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self.outline_list = QListWidget(self.splitter)
        self.outline_list.setObjectName("DocumentOutlineList")
        self.outline_list.setMinimumWidth(140)
        self.outline_list.setMaximumWidth(280)
        self.outline_list.itemClicked.connect(self._on_outline_item_clicked)
        self.outline_list.hide()

        self.content_stack = QStackedWidget(self.splitter)

        self.browser = QTextBrowser(self.content_stack)
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(self._on_anchor_clicked)
        self.browser.installEventFilter(self)
        self.browser.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.content_stack.addWidget(self.browser)

        self.ql_preview = QuickLookPreviewWidget(self.content_stack)
        self.content_stack.addWidget(self.ql_preview)

        self.splitter.addWidget(self.outline_list)
        self.splitter.addWidget(self.content_stack)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        layout.addWidget(self.splitter, stretch=1)

        # 3. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self._doc_search = DocumentSearch(self.search_bar, lambda: self.browser)
        self.search_bar.closed.connect(self._on_search_closed)
        layout.addWidget(self.search_bar)

        # 4. Bottom Footer / Navigation Toolbar
        self.footer_widget = CenteredFooterBar(self)
        self.footer_widget.setObjectName("DocumentFooter")

        self.pagination = PaginationCapsule(self.footer_widget, item_unit_name="Page")
        self.prev_btn = self.pagination.prev_btn
        self.page_spin = self.pagination.page_spin
        self.total_lbl = self.pagination.total_lbl
        self.next_btn = self.pagination.next_btn

        self.prev_btn.clicked.connect(self.go_prev_page)
        self.next_btn.clicked.connect(self.go_next_page)
        self.page_spin.valueChanged.connect(self.jump_to_page)
        self.footer_widget.center_layout.addWidget(self.pagination)

        self.info_lbl = QLabel(self.footer_widget)
        self.info_lbl.setStyleSheet(f"color: #8c959f; font-size: {font_px('caption')}px;")
        self.footer_widget.right_layout.addWidget(self.info_lbl)

        layout.addWidget(self.footer_widget)

        # Zoom shortcuts
        self._zoom_in = QShortcut(QKeySequence.StandardKey.ZoomIn, self)
        self._zoom_in.activated.connect(self.browser.zoomIn)
        self._zoom_out = QShortcut(QKeySequence.StandardKey.ZoomOut, self)
        self._zoom_out.activated.connect(self.browser.zoomOut)

        self._connect_theme_signal()
        self._apply_theme()

    @property
    def is_loading(self) -> bool:
        return bool(self._parse_jobs or self._ql_jobs or self._odt_job.is_running or self._textutil_generation in self._textutil_jobs)

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        try:
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
            self._theme_connected = True
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            _log.debug("ThemeManager subscription skipped: %s", exc)

    def _is_dark_theme(self) -> bool:
        try:
            if ThemeManager.instance().is_dark():
                return True
        except Exception as exc:
            _ = exc
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _on_theme_changed(self, *_args: object) -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        dark = self._is_dark_theme()
        if self._applied_dark == dark:
            return
        self._applied_dark = dark
        self._updating_theme = True
        try:
            if dark:
                self.error_banner.setStyleSheet(
                    "QFrame#ErrorBanner { background-color: #3f3217; border-bottom: 1px solid #6b5323; padding: 4px; }"
                )
                self.error_label.setStyleSheet("color: #f6d57a; font-weight: 500;")
                self.info_lbl.setStyleSheet(f"color: #9da5b0; font-size: {font_px('caption')}px;")
            else:
                self.error_banner.setStyleSheet(
                    "QFrame#ErrorBanner { background-color: #fff3cd; border-bottom: 1px solid #ffeeba; padding: 4px; }"
                )
                self.error_label.setStyleSheet("color: #856404; font-weight: 500;")
                self.info_lbl.setStyleSheet(f"color: #8c959f; font-size: {font_px('caption')}px;")
        finally:
            self._updating_theme = False
        if self._last_pages:
            self._render_pages(self._last_pages, self._last_total_words, preserve_page=self._current_page)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if not getattr(self, "_updating_theme", False) and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_theme()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched == self.browser and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_PageDown:
                if self._total_pages > 1 and self._current_page < self._total_pages:
                    self.go_next_page()
                    return True
            elif event.key() == Qt.Key.Key_PageUp:
                if self._total_pages > 1 and self._current_page > 1:
                    self.go_prev_page()
                    return True
        return super().eventFilter(watched, event)

    def go_next_page(self) -> None:
        """Navigate to the next page."""
        if self._total_pages > 1 and self._current_page < self._total_pages:
            self.jump_to_page(self._current_page + 1)

    def go_prev_page(self) -> None:
        """Navigate to the previous page."""
        if self._total_pages > 1 and self._current_page > 1:
            self.jump_to_page(self._current_page - 1)

    def jump_to_page(self, page_num: int) -> None:
        """Jump to specified 1-based page number."""
        if self._total_pages <= 0:
            return
        page_num = max(1, min(page_num, self._total_pages))
        self._current_page = page_num
        self._is_jumping = True

        self.page_spin.blockSignals(True)
        self.page_spin.setValue(page_num)
        self.page_spin.blockSignals(False)
        self._update_nav_buttons()

        self.browser.scrollToAnchor(f"page_{page_num}")
        self._jump_timer.start(150)

    def _finish_jump(self) -> None:
        self._is_jumping = False

    def _update_nav_buttons(self) -> None:
        has_pages = self._total_pages > 1
        self.prev_btn.setEnabled(has_pages and self._current_page > 1)
        self.next_btn.setEnabled(has_pages and self._current_page < self._total_pages)
        self.footer_widget.do_layout()

    def _on_scroll(self, value: int) -> None:
        if self._is_jumping or not self._page_start_blocks or self._total_pages <= 1:
            return

        scrollbar = self.browser.verticalScrollBar()
        if scrollbar.value() <= 5:
            idx = 1
        elif scrollbar.maximum() > 0 and scrollbar.value() >= scrollbar.maximum() - 5:
            idx = self._total_pages
        else:
            top_cursor = self.browser.cursorForPosition(QPoint(20, 20))
            top_block = top_cursor.blockNumber()
            idx = bisect.bisect_right(self._page_start_blocks, top_block)
            idx = max(1, min(idx, self._total_pages))

        if idx != self._current_page:
            self._current_page = idx
            self.page_spin.blockSignals(True)
            self.page_spin.setValue(idx)
            self.page_spin.blockSignals(False)
            self._update_nav_buttons()

    def show_search_bar(self) -> None:
        """Display search bar for finding text in document."""
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Search *text* in the rendered content (counted, highlighted, wrapping)."""
        self._doc_search.search(text, forward)

    def _on_anchor_clicked(self, url: QUrl) -> None:
        """Handle in-document heading/footnote anchors and safe external links."""
        raw = url.toString()
        if raw.startswith("#"):
            self.browser.scrollToAnchor(raw[1:])
            return
        if url.hasFragment() and not url.scheme():
            self.browser.scrollToAnchor(url.fragment())
            return
        if url.scheme().lower() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)

    def _toggle_outline_sidebar(self) -> None:
        self.outline_list.setVisible(self.outline_btn.isChecked())

    def _populate_outline(self, headings: list[tuple[int, str, str]]) -> None:
        self._headings = list(headings)
        self.outline_list.clear()
        for level, text, anchor in self._headings:
            indent = "  " * max(0, level - 1)
            item = QListWidgetItem(f"{indent}{text}", self.outline_list)
            item.setData(Qt.ItemDataRole.UserRole, anchor)
            item.setToolTip(text)
            self.outline_list.addItem(item)
        self.outline_btn.setEnabled(bool(self._headings))
        if not self._headings:
            self.outline_btn.setChecked(False)
            self.outline_list.hide()

    def _on_outline_item_clicked(self, item: QListWidgetItem) -> None:
        anchor = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(anchor, str) and anchor:
            self.content_stack.setCurrentWidget(self.browser)
            self.browser.scrollToAnchor(anchor)

    def _on_quicklook_toggled(self) -> None:
        self.toggle_quicklook_preview(self.quicklook_btn.isChecked())

    def _cancel_quicklook_job(self) -> None:
        self._ql_generation += 1
        if self._ql_cancel is not None:
            self._ql_cancel.set()
            self._ql_cancel = None
        self._ql_jobs.clear()

    def toggle_quicklook_preview(self, enabled: bool) -> None:
        """Toggle between built-in rich HTML view and macOS QuickLook (qlmanage) preview."""
        self._cancel_quicklook_job()
        gen = self._ql_generation
        self.quicklook_btn.blockSignals(True)
        self.quicklook_btn.setChecked(enabled)
        self.quicklook_btn.blockSignals(False)

        if not enabled:
            self.content_stack.setCurrentWidget(self.browser)
            return

        if not self.filepath or not is_qlmanage_available():
            self._show_error(tr("macOS QuickLook preview is not available in this environment."))
            self.quicklook_btn.blockSignals(True)
            self.quicklook_btn.setChecked(False)
            self.quicklook_btn.blockSignals(False)
            self.content_stack.setCurrentWidget(self.browser)
            return

        self.ql_preview.show_message(tr("Generating QuickLook preview…"))
        self.content_stack.setCurrentWidget(self.ql_preview)
        cancel_ev = threading.Event()
        self._ql_cancel = cancel_ev
        job = QlmanageRunnable(self.filepath, gen, cancel=cancel_ev)
        job.signals.finished.connect(
            self._on_qlmanage_finished, Qt.ConnectionType.QueuedConnection
        )
        self._ql_jobs[gen] = job.signals
        QThreadPool.globalInstance().start(job)

    def _on_qlmanage_finished(
        self,
        generation: int,
        filepath: str,
        preview_path: object,
        temp_dir: object,
        error: object,
    ) -> None:
        self._ql_jobs.pop(generation, None)
        td = temp_dir if isinstance(temp_dir, str) else None
        if generation != self._ql_generation or filepath != self.filepath:
            cleanup_temp_dir(td)
            return
        if isinstance(preview_path, str) and os.path.isfile(preview_path):
            kind = "pdf" if preview_path.lower().endswith(".pdf") else "image"
            if self.ql_preview.show_preview(preview_path, kind=kind, temp_dir=td):
                self.content_stack.setCurrentWidget(self.ql_preview)
                return
        cleanup_temp_dir(td)
        err_msg = str(error) if error else tr("QuickLook preview failed.")
        self._show_error(safe_tr("QuickLook fallback to built-in view: %s", err_msg))
        self.quicklook_btn.blockSignals(True)
        self.quicklook_btn.setChecked(False)
        self.quicklook_btn.blockSignals(False)
        self.content_stack.setCurrentWidget(self.browser)

    def load(self, filepath: str, *, async_load: Optional[bool] = None) -> None:
        """Load and display document content (DOCX, DOC, RTF, ODT, or Apple Pages)."""
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self._textutil_generation += 1  # drop any conversion still running
        self._parse_generation += 1
        self._odt_job.cancel()
        self._cancel_quicklook_job()
        self.ql_preview.clear_preview()
        self.content_stack.setCurrentWidget(self.browser)
        self.quicklook_btn.blockSignals(True)
        self.quicklook_btn.setChecked(False)
        self.quicklook_btn.blockSignals(False)
        self.error_banner.hide()
        self.browser.clear()
        self._populate_outline([])

        ext = os.path.splitext(filepath)[1].lower()
        self.quicklook_btn.setVisible(ext == ".docx" and feature_available("quicklook") and is_qlmanage_available())

        if ext == ".pages":
            self._load_pages(filepath)
            return

        try:
            st = os.stat(filepath)
        except OSError:
            self._show_error(tr("Document is empty."))
            self._render_pages([], 0)
            return

        if not stat.S_ISREG(st.st_mode):
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            self._render_pages([], 0)
            return

        if st.st_size == 0:
            self._show_error(tr("Document is empty."))
            self._render_pages([], 0)
            return

        if st.st_size > self.MAX_RENDER_SIZE:
            self._show_error(
                safe_tr(
                    "Error loading file: %s",
                    f"File size ({st.st_size} bytes) exceeds render limit ({self.MAX_RENDER_SIZE} bytes)",
                )
            )
            self._render_pages([], 0)
            return

        if ext in {".docx", ".docm", ".dotx", ".dotm"}:
            use_async = (
                async_load
                if async_load is not None
                else (st.st_size >= self.async_parse_threshold)
            )
            self._load_docx(filepath, use_async=use_async)
        elif ext == ".odt":
            self._load_odt(filepath, use_async=(
                async_load if async_load is not None else st.st_size >= self.async_parse_threshold))
        elif ext in {".doc", ".rtf"}:
            self._load_legacy_doc(filepath, ext)
        else:
            self._load_docx(filepath, use_async=bool(async_load))

    def _load_pages(self, filepath: str) -> None:
        """Load an Apple Pages (.pages) ZIP archive or macOS package bundle via QuickLook preview."""
        if not os.path.exists(filepath):
            self._show_error(tr("Document is empty."))
            self._render_pages([], 0)
            return
        if not os.path.isdir(filepath):
            try:
                st = os.stat(filepath)
                if not stat.S_ISREG(st.st_mode):
                    self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
                    self._render_pages([], 0)
                    return
            except OSError:
                self._show_error(tr("Document is empty."))
                self._render_pages([], 0)
                return

        result = extract_iwork_preview(filepath)
        if result is None:
            self._show_error(
                missing_iwork_preview_message(tr("No embedded QuickLook preview found in this Pages document."))
            )
            self._render_pages([], 0)
            return

        ok = self.ql_preview.show_preview(
            result.preview_path, kind=result.kind, temp_dir=result.temp_dir
        )
        if ok:
            self.content_stack.setCurrentWidget(self.ql_preview)
            self.info_lbl.setText(tr("Apple Pages preview"))
            self.document_loaded.emit()
        else:
            cleanup_temp_dir(result.temp_dir)
            self._show_error(tr("Unable to display embedded Pages preview."))
            self._render_pages([], 0)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _render_pages(
        self,
        pages: list[str],
        total_words: int,
        preserve_page: Optional[int] = None,
    ) -> None:
        """Render segmented pages into HTML cards, extract heading outline, and update navigation."""
        anchored_pages, headings = extract_and_anchor_headings(pages)
        self._last_pages = list(pages)
        self._last_total_words = total_words
        self._populate_outline(headings)

        total_pages = max(1, len(anchored_pages))
        self._total_pages = total_pages
        target_page = max(1, min(preserve_page, total_pages)) if preserve_page else 1
        self._current_page = target_page

        if anchored_pages:
            cards = []
            for idx, p_html in enumerate(anchored_pages, start=1):
                header_tag = safe_tr("Page %d / %d", idx, total_pages)
                cards.append(
                    f'<div class="doc-page">'
                    f'<a name="__doc_page_{idx}"></a><a name="page_{idx}"></a>'
                    f'<div class="page-header"><span class="page-number-tag">{header_tag}</span></div>'
                    f'<div class="page-content">{p_html}</div>'
                    f'</div>'
                )

            css = _build_doc_css(self._is_dark_theme())
            full_html = f"<html><head>{css}</head><body>{''.join(cards)}</body></html>"
            self.browser.setHtml(full_html)

            # Index page header block numbers via unique internal anchors (immune to body text matches).
            self._page_start_blocks.clear()
            anchor_blocks: dict[int, int] = {}
            doc = self.browser.document()
            block = doc.begin()
            while block.isValid():
                it = block.begin()
                while not it.atEnd():
                    frag = it.fragment()
                    if frag.isValid():
                        for name in frag.charFormat().anchorNames():
                            if name.startswith("__doc_page_"):
                                try:
                                    page_i = int(name[11:])
                                    anchor_blocks.setdefault(page_i, block.blockNumber())
                                except ValueError:
                                    pass
                    it += 1
                block = block.next()

            for idx in range(1, total_pages + 1):
                if idx in anchor_blocks:
                    self._page_start_blocks.append(anchor_blocks[idx])
                else:
                    self._page_start_blocks.append(
                        self._page_start_blocks[-1] if self._page_start_blocks else 0
                    )
        else:
            self._page_start_blocks.clear()

        # Update footer controls
        self.page_spin.blockSignals(True)
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(total_pages)
        self.page_spin.setValue(target_page)
        self.page_spin.blockSignals(False)

        self.total_lbl.setText(f"/ {total_pages}")
        if total_words > 0:
            self.info_lbl.setText(safe_tr("%d pages, %d words", total_pages, total_words))
        elif total_pages > 1:
            self.info_lbl.setText(safe_tr("%d pages", total_pages))
        else:
            self.info_lbl.setText("")

        self._update_nav_buttons()
        if preserve_page and target_page > 1 and anchored_pages:
            self.browser.scrollToAnchor(f"page_{target_page}")
        self.document_loaded.emit()

    def _load_docx(self, filepath: str, *, use_async: bool = False) -> None:
        max_width = max(240, self.browser.viewport().width() - 80) if self.browser.viewport().width() > 0 else 720
        if use_async:
            gen = self._parse_generation
            self.browser.setPlainText(tr("Loading document…"))
            job = _DocxParseRunnable(filepath, max_width, gen)
            job.signals.finished.connect(
                self._on_docx_parsed, Qt.ConnectionType.QueuedConnection
            )
            self._parse_jobs[gen] = job.signals
            QThreadPool.globalInstance().start(job)
            return

        try:
            with _open_regular_binary(filepath) as fh:
                doc = open_word_document(fh)
            pages, total_words = DocxRenderer(doc, max_image_width=max_width).render()
            self._apply_docx_result(pages, total_words)
        except (zipfile.BadZipFile, Exception) as e:
            self._show_error(safe_tr("Could not read DOCX document: %s", str(e)))
            self.browser.setPlainText(tr("Unable to display document."))
            self._render_pages([], 0)

    def _load_odt(self, filepath: str, *, use_async: bool) -> None:
        width = max(240, self.browser.viewport().width() - 80)

        def work(context: JobContext) -> tuple[list[str], int]:
            with _open_regular_binary(filepath) as stream:
                return render_text_document(stream, max_image_width=width, check=context.check)

        def fail(error: Exception) -> None:
            _log.debug("Could not read %s as OpenDocument: %s", filepath, error)
            self._load_legacy_doc(filepath, ".odt")

        if use_async:
            self.browser.setPlainText(tr("Loading document…"))
            self._odt_job.start(work, on_done=lambda result: self._apply_docx_result(*result), on_error=fail)
            return
        try:
            result = work(JobContext(lambda _value: None))
        except Exception as exc:  # damaged files fail in many ways
            fail(exc)
            return
        self._apply_docx_result(*result)

    def _on_docx_parsed(
        self,
        generation: int,
        filepath: str,
        pages: object,
        total_words: int,
        error: object,
    ) -> None:
        self._parse_jobs.pop(generation, None)
        if generation != self._parse_generation or filepath != self.filepath or not self._is_loaded:
            return
        if error is not None or not isinstance(pages, list):
            self._show_error(safe_tr("Could not read DOCX document: %s", str(error or "")))
            self.browser.setPlainText(tr("Unable to display document."))
            self._render_pages([], 0)
            return
        self._apply_docx_result(pages, total_words)

    def _apply_docx_result(self, pages: list[str], total_words: int) -> None:
        if not pages:
            css = _build_doc_css(self._is_dark_theme())
            self.browser.setHtml(
                f"<html><head>{css}</head><body><p><i>{tr('(Document contains no readable content)')}</i></p></body></html>"
            )
            self._render_pages([], 0)
            return
        self._render_pages(pages, total_words)

    def _load_legacy_doc(self, filepath: str, ext: str) -> None:
        # On macOS, textutil natively converts doc, rtf and odt to HTML. It can
        # take a long time (or hang) on large or damaged files, so it runs on a
        # pool thread with a timeout instead of blocking the GUI.
        if sys.platform == "darwin":
            self._textutil_generation += 1
            job = _TextutilRunnable(filepath, ext, self._textutil_generation)
            job.signals.finished.connect(
                self._on_textutil_finished, Qt.ConnectionType.QueuedConnection
            )
            self._textutil_jobs[self._textutil_generation] = job.signals
            self.browser.setPlainText(tr("Converting document…"))
            QThreadPool.globalInstance().start(job)
            return
        self._load_legacy_fallback(filepath, ext)

    def _on_textutil_finished(
        self, generation: int, filepath: str, ext: str, html_text: object
    ) -> None:
        self._textutil_jobs.pop(generation, None)
        if generation != self._textutil_generation or filepath != self.filepath:
            return  # another file was loaded (or the panel cleaned up) meanwhile
        if isinstance(html_text, str) and html_text.strip():
            try:
                self._render_textutil_html(html_text)
                return
            except Exception as exc:  # malformed HTML must not break the viewer
                _log.debug("Rendering textutil output failed: %s", exc)
        self._load_legacy_fallback(filepath, ext)

    def _render_textutil_html(self, html_text: str) -> None:
        body_match = re.search(r"<body[^>]*>(.*?)</body>", html_text, re.DOTALL | re.IGNORECASE)
        body_html = body_match.group(1) if body_match else html_text
        # textutil puts paragraph / heading classes in a <head><style> block;
        # carry it into every page so headings and fonts keep their look.
        styles = "".join(re.findall(r"<style[^>]*>.*?</style>", html_text, re.DOTALL | re.IGNORECASE))
        blocks = [
            m.group(0)
            for m in _TEXTUTIL_BLOCK_RE.finditer(body_html)
        ]
        p_tags = blocks or [body_html]
        if styles:
            p_tags[0] = styles + p_tags[0]
        pages: list[str] = []
        curr_page: list[str] = []
        curr_chars = 0
        total_words = 0
        for p in p_tags:
            plain = re.sub(r"<[^>]+>", "", p)
            total_words += len(re.findall(r"\b\w+\b", plain))
            curr_page.append(p)
            curr_chars += len(plain)
            if curr_chars >= 2000:
                pages.append("".join(curr_page))
                curr_page = []
                curr_chars = 0
        if curr_page:
            pages.append("".join(curr_page))
        self._render_pages(pages or [body_html], total_words)

    def _load_legacy_fallback(self, filepath: str, ext: str) -> None:
        # Fallback text extraction
        try:
            with _open_regular_binary(filepath) as f:
                raw = f.read(1024 * 1024)
            extracted = _extract_printable_text(raw)
            self._show_error(
                safe_tr("Showing extracted text preview for legacy format (%s).", ext)
            )
            paragraphs = extracted.split("<br/>")
            pages = []
            curr_page = []
            curr_chars = 0
            total_words = 0
            for p in paragraphs:
                if not p.strip():
                    continue
                words = len(re.findall(r"\b\w+\b", p))
                total_words += words
                curr_page.append(f"<p>{p}</p>")
                curr_chars += len(p)
                if curr_chars >= 2000:
                    pages.append("".join(curr_page))
                    curr_page = []
                    curr_chars = 0
            if curr_page:
                pages.append("".join(curr_page))
            self._render_pages(pages or [f"<p>{extracted}</p>"], total_words)
        except Exception as e:
            self._show_error(safe_tr("Error loading file: %s", str(e)))
            self.browser.setPlainText("")
            self._render_pages([], 0)

    def cleanup(self) -> None:
        super().cleanup()
        self._textutil_generation += 1
        self._parse_generation += 1
        self._odt_job.cancel()
        self._cancel_quicklook_job()
        self._parse_jobs.clear()
        self._ql_jobs.clear()
        if hasattr(self, "ql_preview"):
            self.ql_preview.cleanup()
        if hasattr(self, "content_stack"):
            self.content_stack.setCurrentWidget(self.browser)
        if hasattr(self, "outline_list"):
            self._populate_outline([])
        if hasattr(self, "_jump_timer") and self._jump_timer.isActive():
            self._jump_timer.stop()
        if getattr(self, "_theme_connected", False):
            self._theme_connected = False
            try:
                safe_disconnect(ThemeManager.instance().theme_changed, self._on_theme_changed)
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                _log.debug("ThemeManager disconnect skipped: %s", exc)
        self._last_pages = []
        self._last_total_words = 0
        self.browser.clear()
        self._current_page = 1
        self._total_pages = 1
        self._page_start_blocks.clear()
        self._is_jumping = False
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(1)
        self.page_spin.setMaximum(1)
        self.page_spin.blockSignals(False)
        self.total_lbl.setText("/ 1")
        self.info_lbl.setText("")
        self._update_nav_buttons()

    def closeEvent(self, event) -> None:
        self.cleanup()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        if hasattr(self, "outline_btn"):
            self.outline_btn.setText(tr("Outline"))
            self.outline_btn.setToolTip(tr("Toggle Heading Outline Sidebar"))
        if hasattr(self, "quicklook_btn"):
            self.quicklook_btn.setText(tr("QuickLook"))
            self.quicklook_btn.setToolTip(tr("Toggle macOS QuickLook High-Fidelity Preview"))
        if hasattr(self, "search_bar"):
            self.search_bar.retranslate_ui()
        if hasattr(self, "pagination"):
            self.pagination.update_tooltips()
        else:
            self.prev_btn.setToolTip(tr("Previous Page"))
            self.next_btn.setToolTip(tr("Next Page"))
            self.page_spin.setToolTip(tr("Page Number"))

