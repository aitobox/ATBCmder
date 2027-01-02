"""MarkdownPanel — Native rich text, split preview/source, Pygments highlighting,
outline sidebar, and HTML/PDF export for Markdown files.
"""
from __future__ import annotations

import io
import logging
import os
import stat
import sys
import warnings
from typing import Any, BinaryIO, Callable, Optional

from PySide6.QtCore import QEvent, QTimer, QUrl, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .code_viewer import CodeViewerWidget
from .document_pdf import PdfExport
from .highlighter_pygments import PygmentsHighlighter
from .html_zoom import HtmlZoomMixin
from .job_bar import JobBar
from .link_policy import LinkPolicy
from .markdown_document import (
    LoadedMarkdown,
    MarkdownExcerpt,
    PreviewPiece,
    load_markdown,
    render_content,
)
from .markdown_renderer import build_full_markdown_html
from .markdown_renderer import build_markdown_css as _build_markdown_css
from .outline_tracker import OutlineTracker
from .paged_preview import PagedPreview, PartBar
from .paged_search import PagedSearch
from .panel_job import PanelJobSlot
from .preview_images import ImageRef, ImageTextBrowser
from .search_bar import ViewerSearchBar
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)

_MARKDOWN_CSS = _build_markdown_css(False)

#: Data roles of an outline item; looking enum members up is slow for thousands of headings.
_ANCHOR_ROLE = int(Qt.ItemDataRole.UserRole)
_NAME_ROLE = _ANCHOR_ROLE + 1
_LINE_ROLE = _ANCHOR_ROLE + 2

MODE_PREVIEW = "preview"
MODE_SOURCE = "source"
MODE_SPLIT = "split"

#: The preview follows the source to another part once scrolling has paused this long.
PART_SYNC_DELAY_MS = 200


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


def _mode_button_text(preview_mode: bool) -> str:
    """Return platform-aware toggle button label for preview/source mode."""
    if preview_mode:
        return tr("Source (⌘⇧V)") if sys.platform == "darwin" else tr("Source (Ctrl+Shift+V)")
    return tr("Preview (⌘⇧V)") if sys.platform == "darwin" else tr("Preview (Ctrl+Shift+V)")


class MarkdownPanel(HtmlZoomMixin, BaseViewerPanel):
    """Rich viewer for Markdown files supporting styled HTML preview, synced split view,
    syntax-highlighted raw source, outline sidebar, and HTML/PDF export.
    """

    # Larger files open in TextPanel.
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.MARKDOWN]

    SUPPORTED_EXTENSIONS = frozenset({".md", ".markdown", ".rst"})

    CAPABILITIES = (
        ViewerCapabilities.SEARCH
        | ViewerCapabilities.SEARCH_OPTIONS
        | ViewerCapabilities.ZOOM
        | ViewerCapabilities.EDIT_HANDOFF
    )
    REUSABLE = True

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MarkdownPanel")

        self.filepath: str = ""
        self._raw_content: str = ""
        self._raw_html_body: str = ""
        self._rendered_html: str = ""
        self._is_preview_mode: bool = True
        self._view_mode: str = MODE_PREVIEW
        self._syncing_scroll: bool = False
        self._outline_items: list[QTreeWidgetItem] = []
        self._stats_info: Optional[tuple[int, int, int]] = None
        self._updating_theme: bool = False
        self._theme_connected: bool = False
        self._rendered_css: str = ""
        self._source_pending: bool = False
        self._rendered_dark: bool = False
        self._images: dict[str, ImageRef] = {}
        self._job = PanelJobSlot(self)
        self._part_timer = QTimer(self)
        self._part_timer.setSingleShot(True)
        self._part_timer.setInterval(PART_SYNC_DELAY_MS)
        self._part_timer.timeout.connect(self._show_part_of_source)

        self._pdf_export: Optional[PdfExport] = None
        #: The outline entry that was clicked while its part is still being put in place.
        self._chosen_heading: Optional[QTreeWidgetItem] = None

        self._setup_ui()
        self._outline_tracker = OutlineTracker(self.outline_tree, self.browser, self.source_edit)
        self._connect_signals()

    @property
    def is_loading(self) -> bool:
        return self._job.is_running or self._preview.is_filling

    @property
    def view_mode(self) -> str:
        """Return active view mode: ``'preview'``, ``'source'``, or ``'split'``."""
        return self._view_mode

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        # The application palette is updated synchronously by ThemeManager; the widget's
        # own palette may still be the previous appearance while theme_changed is delivered.
        app = QApplication.instance()
        return app is not None and app.palette().window().color().lightness() < 128

    def _apply_theme(self) -> None:
        """Apply paired theme foreground/background colors across toolbar, outline, source, and preview."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                bar_bg, bar_border, bar_fg = "#25272b", "#3a3d42", "#f2f2f7"
                secondary_fg = "#a7a7ad"
                outline_bg, outline_border = "#1e2228", "#3a3d42"
                tree_bg, tree_alt, tree_fg, tree_border = "#1c222b", "#202733", "#f2f2f7", "#3d4b60"
                sel_bg, sel_fg = "#006bd6", "#ffffff"
                browser_bg, browser_fg = "#161b22", "#e6edf3"
            else:
                bar_bg, bar_border, bar_fg = "#f6f8fa", "#d0d7de", "#24292e"
                secondary_fg = "#57606a"
                outline_bg, outline_border = "#f6f8fa", "#d0d7de"
                tree_bg, tree_alt, tree_fg, tree_border = "#ffffff", "#f6f8fa", "#24292e", "#d0d7de"
                sel_bg, sel_fg = "#0969da", "#ffffff"
                browser_bg, browser_fg = "#f6f8fa", "#24292e"

            self.top_bar.setStyleSheet(
                f"QFrame#MarkdownTopBar {{ background-color: {bar_bg}; color: {bar_fg}; border-bottom: 1px solid {bar_border}; }}"
            )
            self.info_label.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;"
            )
            self.outline_frame.setStyleSheet(
                f"QFrame#MarkdownOutlineFrame {{ background-color: {outline_bg}; color: {bar_fg}; border-right: 1px solid {outline_border}; }}"
            )
            self.outline_tree.setStyleSheet(
                f"QTreeWidget {{ background-color: {tree_bg}; color: {tree_fg}; "
                f"alternate-background-color: {tree_alt}; border: 1px solid {tree_border}; border-radius: 4px; }} "
                f"QTreeWidget::item {{ padding: 3px 0; color: {tree_fg}; }} "
                f"QTreeWidget::item:selected {{ background-color: {sel_bg}; color: {sel_fg}; }}"
            )
            self.empty_outline_lbl.setStyleSheet(
                f"color: {secondary_fg}; font-size: {font_px('footnote')}px; padding: 20px 0; background: transparent;"
            )
            self.browser.setStyleSheet(
                f"QTextBrowser {{ background-color: {browser_bg}; color: {browser_fg}; border: none; }}"
            )
            self.source_highlighter.set_theme(dark)

            if self._raw_content and not self._job.is_running and _build_markdown_css(dark) != self._rendered_css:
                self._render_again(dark)
        finally:
            self._updating_theme = False

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

    def _disconnect_theme_signal(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def closeEvent(self, event: Any) -> None:
        self._disconnect_theme_signal()
        super().closeEvent(event)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Top toolbar / status bar
        self.top_bar = QFrame(self)
        self.top_bar.setObjectName("MarkdownTopBar")
        tb_layout = QHBoxLayout(self.top_bar)
        tb_layout.setContentsMargins(*insets("md", "xs", "lg", "xs"))
        tb_layout.setSpacing(space("md"))

        outline_text = tr("Outline (⌥O)") if sys.platform == "darwin" else tr("Outline (Alt+O)")
        outline_tip = (
            tr("Toggle Document Outline Sidebar (⌥O)")
            if sys.platform == "darwin"
            else tr("Toggle Document Outline Sidebar (Alt+O)")
        )
        self.btn_toggle_outline = QPushButton(outline_text, self.top_bar)
        self.btn_toggle_outline.setCheckable(True)
        self.btn_toggle_outline.setChecked(True)
        self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(outline_tip))
        tb_layout.addWidget(self.btn_toggle_outline)

        self.info_label = QLabel("", self.top_bar)
        tb_layout.addWidget(self.info_label)
        tb_layout.addStretch(1)

        self.btn_split_mode = QPushButton(tr("Split"), self.top_bar)
        self.btn_split_mode.setCheckable(True)
        self.btn_split_mode.setToolTip(tr("Show side-by-side synced Source and Preview"))
        tb_layout.addWidget(self.btn_split_mode)

        self.btn_toggle_mode = QPushButton(_mode_button_text(True), self.top_bar)
        self.btn_toggle_mode.setToolTip(tr("Toggle between rendered preview and raw Markdown source"))
        tb_layout.addWidget(self.btn_toggle_mode)

        self.btn_export = QPushButton(tr("Export ▾"), self.top_bar)
        self.btn_export.setToolTip(tr("Export rendered Markdown as HTML or PDF"))
        self._export_menu = QMenu(self.btn_export)
        self._action_export_html = QAction(tr("Export as HTML…"), self._export_menu)
        self._action_export_pdf = QAction(tr("Export as PDF…"), self._export_menu)
        self._export_menu.addAction(self._action_export_html)
        self._export_menu.addAction(self._action_export_pdf)
        self.btn_export.setMenu(self._export_menu)
        tb_layout.addWidget(self.btn_export)

        self._toolbar_overflow = OverflowController(self.top_bar)

        layout.addWidget(self.top_bar)

        # 2. Main Horizontal Splitter (Outline Sidebar | Content Area)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter, 1)

        # Left: Outline Sidebar Frame
        self.outline_frame = QFrame(self.splitter)
        self.outline_frame.setObjectName("MarkdownOutlineFrame")
        outline_layout = QVBoxLayout(self.outline_frame)
        outline_layout.setContentsMargins(*insets("sm"))
        outline_layout.setSpacing(space("sm"))

        self.outline_filter_edit = QLineEdit(self.outline_frame)
        self.outline_filter_edit.setPlaceholderText(tr("Filter headings..."))
        self.outline_filter_edit.setClearButtonEnabled(True)
        outline_layout.addWidget(self.outline_filter_edit)

        self.outline_tree = QTreeWidget(self.outline_frame)
        self.outline_tree.setHeaderHidden(True)
        self.outline_tree.setAlternatingRowColors(True)
        self.outline_tree.setAnimated(True)
        self.outline_tree.setIndentation(14)
        outline_layout.addWidget(self.outline_tree, 1)

        self.empty_outline_lbl = QLabel(tr("(No outline headings)"), self.outline_frame)
        self.empty_outline_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_outline_lbl.hide()
        outline_layout.addWidget(self.empty_outline_lbl)

        self.splitter.addWidget(self.outline_frame)

        # Right: Content area
        content_widget = QWidget(self.splitter)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        # Main content stack: 0 = Preview, 1 = Source, 2 = Split (Source | Preview)
        self.stack = QStackedWidget(content_widget)
        content_layout.addWidget(self.stack, 1)

        self._preview_host = QWidget(self.stack)
        self._preview_host_layout = QVBoxLayout(self._preview_host)
        self._preview_host_layout.setContentsMargins(0, 0, 0, 0)
        self._preview_host_layout.setSpacing(0)

        self._source_host = QWidget(self.stack)
        self._source_host_layout = QVBoxLayout(self._source_host)
        self._source_host_layout.setContentsMargins(0, 0, 0, 0)
        self._source_host_layout.setSpacing(0)

        self.split_view = QSplitter(Qt.Orientation.Horizontal, self.stack)
        self.split_view.setChildrenCollapsible(False)

        # Preview: QTextBrowser
        self.browser = ImageTextBrowser(self._preview_host)
        self._preview_host_layout.addWidget(self.browser)

        # Source: CodeViewerWidget + PygmentsHighlighter
        self.source_edit = CodeViewerWidget(self._source_host)
        self.source_edit.setReadOnly(True)
        self.source_edit.setUndoRedoEnabled(False)
        self.source_highlighter = PygmentsHighlighter(self.source_edit.document())
        self.source_highlighter.set_theme(self._is_dark_theme())
        self.source_highlighter.set_language("markdown")
        self._source_host_layout.addWidget(self.source_edit)

        # Which part of a long document is in view
        self._preview = PagedPreview(self.browser)
        self.part_bar = PartBar(self._preview, content_widget)
        content_layout.addWidget(self.part_bar)

        self.job_bar = JobBar(content_widget)
        content_layout.addWidget(self.job_bar)

        self.stack.addWidget(self._preview_host)  # index 0
        self.stack.addWidget(self._source_host)   # index 1
        self.stack.addWidget(self.split_view)     # index 2

        # Search Bar
        self.search_bar = ViewerSearchBar(content_widget)
        self.search_bar.hide()
        content_layout.addWidget(self.search_bar)

        self.splitter.addWidget(content_widget)
        self.splitter.setSizes([220, 780])
        self._apply_theme()

    def _connect_signals(self) -> None:
        self.btn_toggle_outline.toggled.connect(self._on_toggle_outline)
        self.btn_toggle_mode.clicked.connect(self._toggle_mode)
        self.btn_split_mode.clicked.connect(self._on_split_button_clicked)
        self._action_export_html.triggered.connect(self.export_html_dialog)
        self._action_export_pdf.triggered.connect(self.export_pdf_dialog)
        self.outline_filter_edit.textChanged.connect(self._apply_outline_filter)
        self.outline_tree.itemClicked.connect(self._on_outline_item_clicked)

        # Bidirectional proportional scroll synchronization for Split view
        self.source_edit.verticalScrollBar().valueChanged.connect(self._on_source_scrolled)
        self.browser.verticalScrollBar().valueChanged.connect(self._on_browser_scrolled)

        self._link_policy = LinkPolicy(
            self.browser, lambda: self.filepath or "", open_in_viewer=self._open_markdown_in_viewer,
            on_anchor=self._go_to_anchor,
        )
        self._doc_search = PagedSearch(
            self.search_bar,
            lambda: (self.source_edit if self._view_mode == MODE_SOURCE else self.browser),
            self._preview,
        )
        self._preview.replaced.connect(self._on_part_replaced)
        self._preview.filled.connect(self._on_part_filled)
        self.job_bar.cancelled.connect(self._cancel_pdf_export)
        self.search_bar.closed.connect(self._on_search_closed)

        # Shortcuts
        QShortcut(QKeySequence("Alt+O"), self, self._toggle_outline_shortcut)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self, self._toggle_mode)
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    # ------------------------------------------------------------------
    # View Modes & Scroll Sync
    # ------------------------------------------------------------------

    def set_view_mode(self, mode: str) -> None:
        """Switch between ``'preview'``, ``'source'``, and ``'split'`` modes."""
        target = mode if mode in (MODE_PREVIEW, MODE_SOURCE, MODE_SPLIT) else MODE_PREVIEW
        self._view_mode = target
        self._is_preview_mode = target == MODE_PREVIEW
        if target != MODE_PREVIEW:
            self._show_pending_source()

        if target == MODE_SPLIT:
            self._preview_host_layout.removeWidget(self.browser)
            self._source_host_layout.removeWidget(self.source_edit)
            self.split_view.addWidget(self.source_edit)
            self.split_view.addWidget(self.browser)
            self.source_edit.show()
            self.browser.show()
            half = max(200, self.stack.width() // 2)
            self.split_view.setSizes([half, half])
            self.stack.setCurrentIndex(2)
            self.btn_split_mode.setChecked(True)
            self.btn_toggle_mode.setText(_mode_button_text(True))
        elif target == MODE_SOURCE:
            self._source_host_layout.addWidget(self.source_edit)
            self._preview_host_layout.addWidget(self.browser)
            self.source_edit.show()
            self.stack.setCurrentIndex(1)
            self.btn_split_mode.setChecked(False)
            self.btn_toggle_mode.setText(_mode_button_text(False))
        else:
            self._preview_host_layout.addWidget(self.browser)
            self._source_host_layout.addWidget(self.source_edit)
            self.browser.show()
            self.stack.setCurrentIndex(0)
            self.btn_split_mode.setChecked(False)
            self.btn_toggle_mode.setText(_mode_button_text(True))
        self.part_bar.set_wanted(target != MODE_SOURCE)

    def _toggle_mode(self) -> None:
        if self._view_mode == MODE_PREVIEW:
            self.set_view_mode(MODE_SOURCE)
        else:
            self.set_view_mode(MODE_PREVIEW)

    def _on_split_button_clicked(self, checked: bool) -> None:
        self.set_view_mode(MODE_SPLIT if checked else MODE_PREVIEW)

    def _on_source_scrolled(self, value: int) -> None:
        if self._view_mode != MODE_SPLIT or self._syncing_scroll:
            return
        src_sb = self.source_edit.verticalScrollBar()
        dst_sb = self.browser.verticalScrollBar()
        src_max = src_sb.maximum()
        dst_max = dst_sb.maximum()
        if src_max <= 0 or dst_max <= 0:
            return
        total = self.source_edit.blockCount()
        line = value / float(src_max) * total
        first, end = self._preview.lines_in_view(total)
        if not first <= line <= end:
            self._part_timer.start()  # once the source has come to rest
            return
        self._part_timer.stop()
        self._syncing_scroll = True
        try:
            ratio = (line - first) / max(1, end - first)
            dst_sb.setValue(int(round(ratio * dst_max)))
        finally:
            self._syncing_scroll = False

    def _show_part_of_source(self) -> None:
        """Bring the part of the preview into view that the source was scrolled to."""
        bar = self.source_edit.verticalScrollBar()
        if self._view_mode != MODE_SPLIT or bar.maximum() <= 0:
            return
        total = self.source_edit.blockCount()
        line = bar.value() / bar.maximum() * total
        part = self._preview.part_of_line(int(line))
        if part != self._preview.index:
            first = self._preview.parts[part].line
            following = self._preview.parts[part + 1:part + 2]
            end = following[0].line if following else total
            self._preview.show_part(part, place=(line - first) / max(1, end - first))

    def _on_browser_scrolled(self, value: int) -> None:
        if self._view_mode != MODE_SPLIT or self._syncing_scroll or self._preview.is_filling:
            return
        src_sb = self.browser.verticalScrollBar()
        dst_sb = self.source_edit.verticalScrollBar()
        src_max = src_sb.maximum()
        dst_max = dst_sb.maximum()
        if src_max <= 0 or dst_max <= 0:
            return
        total = self.source_edit.blockCount()
        first, end = self._preview.lines_in_view(total)
        self._syncing_scroll = True
        try:
            ratio = (first + value / float(src_max) * (end - first)) / max(1, total)
            dst_sb.setValue(int(round(ratio * dst_max)))
        finally:
            self._syncing_scroll = False

    # ------------------------------------------------------------------
    # Links, Zoom, Export
    # ------------------------------------------------------------------

    def _on_browser_anchor_clicked(self, url: QUrl) -> None:
        """Route a clicked link through the shared viewer link policy."""
        self._link_policy.handle(url)

    def _open_markdown_in_viewer(self, path: str) -> bool:
        """Open a linked Markdown document in the hosting viewer window."""
        window = self.window()
        open_file = getattr(window, "open_file", None)
        if window is self or not callable(open_file):
            return False
        open_file(path)
        sync = getattr(window, "sync_current_file", None)
        if callable(sync):
            sync(path)
        return True

    def zoom_in(self) -> None:
        if self._view_mode in (MODE_SOURCE, MODE_SPLIT):
            self.source_edit.zoom_in()
        if self._view_mode != MODE_SOURCE:
            super().zoom_in()

    def zoom_out(self) -> None:
        if self._view_mode in (MODE_SOURCE, MODE_SPLIT):
            self.source_edit.zoom_out()
        if self._view_mode != MODE_SOURCE:
            super().zoom_out()

    def reset_zoom(self) -> None:
        self.source_edit.zoom_reset()
        super().reset_zoom()

    def render_zoomed(self) -> None:
        self._preview.refill()

    def export_html(self, output_path: str) -> bool:
        """Write self-contained rendered HTML to *output_path*."""
        if not output_path or not self._rendered_html:
            return False
        try:
            with open(output_path, "w", encoding="utf-8") as fh:
                fh.write(self._rendered_html)
            return True
        except OSError as exc:
            _log.warning("Failed to export Markdown HTML to %s: %s", output_path, exc)
            return False

    def export_pdf(self, output_path: str) -> bool:
        """Print rendered Markdown preview to a PDF file and wait until it is written."""
        if not output_path or not self._rendered_html:
            return False
        export = self._new_pdf_export(output_path)
        try:
            return export.run()
        finally:
            export.deleteLater()

    def export_html_dialog(self) -> None:
        """Prompt user for a destination HTML path and export rendered preview."""
        if not self._rendered_html:
            return
        stem = os.path.splitext(self.filepath)[0] if self.filepath else "document"
        target, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Markdown as HTML"),
            f"{stem}.html",
            tr("HTML Files (*.html *.htm);;All Files (*)"),
        )
        if not target:
            return
        if not self.export_html(target):
            QMessageBox.warning(
                self,
                tr("Export Failed"),
                safe_tr("Could not export HTML to '%s'.", target),
            )

    def export_pdf_dialog(self) -> None:
        """Prompt user for a destination PDF path and export rendered preview."""
        if not self._rendered_html:
            return
        stem = os.path.splitext(self.filepath)[0] if self.filepath else "document"
        target, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Markdown as PDF"),
            f"{stem}.pdf",
            tr("PDF Files (*.pdf);;All Files (*)"),
        )
        if target:
            self._start_pdf_export(target)

    def _new_pdf_export(self, target: str) -> PdfExport:
        return PdfExport(
            self, [part.slices for part in self._preview.parts], self._page_maker(self._rendered_dark), target, self._images,
            self.browser.document().baseUrl())

    def _start_pdf_export(self, target: str) -> None:
        """Write the PDF a little at a time; the bar below the preview shows the progress."""
        self._cancel_pdf_export()
        export = self._pdf_export = self._new_pdf_export(target)
        export.progressed.connect(
            lambda percent: self.job_bar.show_progress(safe_tr("Exporting PDF… %d%%", percent)))

        def done(success: bool) -> None:
            self._pdf_export = None
            export.deleteLater()
            self.job_bar.reset()
            if not success:
                QMessageBox.warning(
                    self,
                    tr("Export Failed"),
                    safe_tr("Could not export PDF to '%s'.", target),
                )

        export.finished.connect(done)
        export.start()

    def _cancel_pdf_export(self) -> None:
        export, self._pdf_export = self._pdf_export, None
        if export is not None:
            export.cancel()
            export.deleteLater()
        self.job_bar.reset()

    # ------------------------------------------------------------------
    # Outline & Navigation
    # ------------------------------------------------------------------

    def _toggle_outline_shortcut(self) -> None:
        self.btn_toggle_outline.setChecked(not self.btn_toggle_outline.isChecked())

    def _on_toggle_outline(self, checked: bool) -> None:
        self.outline_frame.setVisible(checked)
        if checked:
            self.splitter.setSizes([220, max(200, self.width() - 220)])

    def _apply_outline_filter(self) -> None:
        query = self.outline_filter_edit.text().strip().lower()
        if not query:
            for item in self._outline_items:
                item.setHidden(False)
            return

        def check_item(item: QTreeWidgetItem) -> bool:
            text = item.text(0).lower()
            self_match = query in text

            child_matched = False
            for i in range(item.childCount()):
                if check_item(item.child(i)):
                    child_matched = True

            visible = self_match or child_matched
            item.setHidden(not visible)
            if child_matched:
                item.setExpanded(True)
            return visible

        root = self.outline_tree.invisibleRootItem()
        for i in range(root.childCount()):
            check_item(root.child(i))

    def _on_outline_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if not item:
            return
        anchor_id = item.data(0, _ANCHOR_ROLE)
        heading_name = item.data(0, _NAME_ROLE)
        line_number = item.data(0, _LINE_ROLE)

        if self._view_mode in (MODE_PREVIEW, MODE_SPLIT) and anchor_id:
            self._preview.go_to_anchor(str(anchor_id))

        if self._view_mode in (MODE_SOURCE, MODE_SPLIT):
            if isinstance(line_number, int) and line_number >= 1:
                self.source_edit.goto_line(line_number)
                if self._view_mode == MODE_SOURCE:
                    self.source_edit.setFocus()
            elif heading_name:
                self._jump_to_source_heading(str(heading_name))
        # A heading near the end cannot scroll to the top; it is still the chosen one.
        self.outline_tree.setCurrentItem(item)
        self._chosen_heading = item if self._preview.is_filling else None

    def _go_to_anchor(self, name: str) -> bool:
        self._preview.go_to_anchor(name)
        return True

    def _jump_to_source_heading(self, heading_name: str) -> None:
        doc = self.source_edit.document()
        cursor = self.source_edit.textCursor()
        lines = self._raw_content.splitlines()
        for line_idx, line in enumerate(lines):
            clean_line = line.lstrip("#").strip()
            if heading_name == clean_line or (clean_line and clean_line in heading_name):
                block = doc.findBlockByLineNumber(line_idx)
                if block.isValid():
                    cursor.setPosition(block.position())
                    self.source_edit.setTextCursor(cursor)
                    self.source_edit.centerCursor()
                    self.source_edit.setFocus()
                    break

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        if self._view_mode == MODE_SOURCE:
            self.source_edit.setFocus()
        else:
            self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Search *text* in the rendered content (counted, highlighted, wrapping)."""
        self._doc_search.search(text, forward)

    # ------------------------------------------------------------------
    # Load & Cleanup
    # ------------------------------------------------------------------

    def load(self, filepath: str) -> None:
        self._connect_theme_signal()
        self._job.cancel()
        self._cancel_pdf_export()
        self._preview.reset()
        self._outline_tracker.set_items([])
        self.filepath = filepath
        self._is_loaded = True
        self.browser.clear()
        self.source_edit.clear()
        self.outline_tree.clear()
        self._outline_items.clear()
        self._chosen_heading = None
        self.outline_filter_edit.clear()
        self._raw_content = ""
        self._raw_html_body = ""
        self._rendered_html = ""
        self._stats_info = None
        self._rendered_css = ""
        self._source_pending = False
        self.btn_export.setEnabled(False)

        try:
            st = os.stat(filepath)
        except OSError:
            self.info_label.setText(tr("File does not exist."))
            return

        if not stat.S_ISREG(st.st_mode):
            self.info_label.setText(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size > self.MAX_RENDER_SIZE:
            self.info_label.setText(
                safe_tr(
                    "Error rendering: %s",
                    f"File size ({st.st_size} bytes) exceeds render limit ({self.MAX_RENDER_SIZE} bytes)",
                )
            )
            return

        # Relative images resolve against the file's folder; set it before any HTML.
        base_dir = os.path.dirname(os.path.abspath(filepath))
        self.browser.document().setBaseUrl(QUrl.fromLocalFile(base_dir + os.sep))
        self.set_view_mode(MODE_PREVIEW)
        self.info_label.setText(tr("Loading…"))
        dark = self._is_dark_theme()
        title = os.path.basename(filepath)
        self.source_highlighter.set_language(".rst" if title.lower().endswith(".rst") else ".md")
        self._preview.begin(self._page_maker(dark))
        self._job.start(
            lambda ctx: load_markdown(
                lambda: _open_regular_binary(filepath), is_dark=dark, title=title, context=ctx,
                filepath=filepath),
            on_partial=self._show_partial,
            on_done=self._show_loaded,
            on_error=self._show_load_error,
        )

    def _page_maker(self, dark: bool) -> Callable[[str], str]:
        """Turns a slice into a page in the current zoom."""
        return lambda body: self.zoomed(build_full_markdown_html(body, is_dark=dark))

    def _show_partial(self, partial: MarkdownExcerpt | PreviewPiece) -> None:
        """Show the raw text at once, and the preview as soon as some of it is rendered."""
        if isinstance(partial, MarkdownExcerpt):
            self.browser.setPlainText(partial.text)
        else:
            self._preview.add_piece(partial)

    def _show_loaded(self, loaded: LoadedMarkdown) -> None:
        """Show a freshly loaded file with its outline."""
        self._adopt(loaded)
        self._source_pending = True
        if self._view_mode != MODE_PREVIEW:
            self._show_pending_source()
        self._build_outline(loaded.toc_tokens)
        self._apply_outline_filter()
        self._stats_info = (loaded.lines, loaded.words, len(self._outline_items))
        self.info_label.setText(safe_tr("%d lines, %d words, %d headings", *self._stats_info))
        self._follow_appearance()

    def _adopt(self, loaded: LoadedMarkdown) -> None:
        self._raw_content = loaded.content
        self._raw_html_body = loaded.body_html
        self._rendered_html = loaded.full_html
        self._rendered_css = loaded.css
        self._rendered_dark = loaded.is_dark
        self._images = loaded.images
        self.btn_export.setEnabled(True)
        self._preview.complete(loaded)

    def _on_part_replaced(self) -> None:
        self._outline_tracker.set_items([])

    def _on_part_filled(self) -> None:
        self._outline_tracker.set_items(self._outline_items)
        chosen, self._chosen_heading = self._chosen_heading, None
        if chosen is not None:
            self.outline_tree.setCurrentItem(chosen)

    def _follow_appearance(self) -> None:
        if self._is_dark_theme() != (self._rendered_css == _build_markdown_css(True)):
            self._apply_theme()  # the appearance changed while this was rendering

    def _show_load_error(self, error: Exception) -> None:
        if isinstance(error, _SpecialFileError):
            self.info_label.setText(
                safe_tr("Skipped special file '%s': not a regular file", self.filepath))
        else:
            _log.warning("Failed to render Markdown file %s: %s", self.filepath, error)
            self.browser.clear()
            self.set_view_mode(MODE_SOURCE)
            self.info_label.setText(safe_tr("Error rendering: %s", str(error)))

    def _render_again(self, dark: bool) -> None:
        """Render the loaded text for another appearance, keeping the part and its scroll position."""
        content, filepath = self._raw_content, self.filepath
        title = os.path.basename(filepath)

        def show(loaded: LoadedMarkdown) -> None:
            self._adopt(loaded)
            self._follow_appearance()

        self._cancel_pdf_export()
        self._preview.begin(self._page_maker(dark))
        self._job.start(
            lambda ctx: render_content(content, is_dark=dark, title=title, context=ctx, filepath=filepath),
            on_partial=self._preview.add_piece,
            on_done=show,
            on_error=self._show_load_error,
        )

    def _show_pending_source(self) -> None:
        """Fill the source editor the first time it is needed; highlighting it is costly."""
        if self._source_pending:
            self._source_pending = False
            self.source_edit.setPlainText(self._raw_content)

    @staticmethod
    def _add_outline_nodes(
        tok_list: list[dict[str, Any]],
        parent_node: Any,
        outline_items: list[QTreeWidgetItem],
    ) -> None:
        for tok in tok_list:
            name = str(tok.get("name", "")).strip()
            anchor_id = str(tok.get("id", ""))
            line_no = tok.get("line")
            item = QTreeWidgetItem(parent_node, [name])
            if isinstance(line_no, int) and line_no >= 1:
                item.setToolTip(0, safe_tr("%s (Line %d)", name, line_no))
            else:
                item.setToolTip(0, name)
            item.setData(0, _ANCHOR_ROLE, anchor_id)
            item.setData(0, _NAME_ROLE, name)
            item.setData(0, _LINE_ROLE, line_no)
            outline_items.append(item)
            children = tok.get("children", [])
            if children:
                MarkdownPanel._add_outline_nodes(children, item, outline_items)

    def _build_outline(self, tokens: list[dict[str, Any]]) -> None:
        self.outline_tree.setUpdatesEnabled(False)
        self.outline_tree.clear()
        self._outline_items.clear()
        self._chosen_heading = None

        self._add_outline_nodes(tokens, self.outline_tree.invisibleRootItem(), self._outline_items)
        self._outline_tracker.set_items(self._outline_items)
        self.outline_tree.setUpdatesEnabled(True)

        if self._outline_items:
            self.outline_tree.show()
            self.empty_outline_lbl.hide()
            self.outline_tree.expandToDepth(1)
        else:
            self.outline_tree.hide()
            self.empty_outline_lbl.show()

    def cleanup(self) -> None:
        super().cleanup()
        self._job.cancel()
        self._cancel_pdf_export()
        self._part_timer.stop()
        self._preview.reset()
        self._images = {}
        self._outline_tracker.set_items([])
        self.browser.clear_images()
        self._source_pending = False
        self._rendered_css = ""
        self._disconnect_theme_signal()
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.outline_filter_edit.clear()
        self.browser.clear()
        self.source_edit.clear()
        self.outline_tree.clear()
        self._outline_items.clear()
        self._chosen_heading = None
        self._raw_content = ""
        self._raw_html_body = ""
        self._rendered_html = ""
        self._stats_info = None
        self.info_label.setText("")

    def retranslate_ui(self) -> None:
        if sys.platform == "darwin":
            self.btn_toggle_outline.setText(tr("Outline (⌥O)"))
            self.btn_toggle_outline.setToolTip(
                enhance_tooltip_with_dual_shortcuts(tr("Toggle Document Outline Sidebar (⌥O)"))
            )
        else:
            self.btn_toggle_outline.setText(tr("Outline (Alt+O)"))
            self.btn_toggle_outline.setToolTip(
                enhance_tooltip_with_dual_shortcuts(tr("Toggle Document Outline Sidebar (Alt+O)"))
            )
        self.outline_filter_edit.setPlaceholderText(tr("Filter headings..."))
        self.empty_outline_lbl.setText(tr("(No outline headings)"))
        self.btn_split_mode.setText(tr("Split"))
        self.btn_split_mode.setToolTip(tr("Show side-by-side synced Source and Preview"))
        self.btn_toggle_mode.setText(_mode_button_text(self._view_mode != MODE_SOURCE))
        self.btn_toggle_mode.setToolTip(tr("Toggle between rendered preview and raw Markdown source"))
        self.btn_export.setText(tr("Export ▾"))
        self.btn_export.setToolTip(tr("Export rendered Markdown as HTML or PDF"))
        self._action_export_html.setText(tr("Export as HTML…"))
        self._action_export_pdf.setText(tr("Export as PDF…"))
        self.search_bar.retranslate_ui()
        self.part_bar.refresh()
        self.job_bar.retranslate_ui()
        if self._stats_info is not None:
            self.info_label.setText(
                safe_tr("%d lines, %d words, %d headings", *self._stats_info)
            )
