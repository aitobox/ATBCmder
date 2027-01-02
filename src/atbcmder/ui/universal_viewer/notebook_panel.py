"""NotebookPanel — offline viewer for Jupyter notebooks (.ipynb) and ``# %%`` Python scripts.

Cells and long outputs fold; the outline, syntax highlighting, ANSI tracebacks and
.py/.html export work on both formats.  Parsing and rendering a larger notebook
happens on a worker thread, and :class:`~.html_filler.HtmlFiller` adds the cells to
the page a few at a time.
"""
from __future__ import annotations

import logging
import os
import stat
from typing import Iterator, Optional

from PySide6.QtCore import QEvent, QPoint, QUrl, Qt
from PySide6.QtGui import QImage, QKeySequence, QShortcut, QTextBlock, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.utils import _is_dark_mode
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .document_search import DocumentSearch
from .html_filler import HtmlFiller
from .html_zoom import HtmlZoomMixin
from .link_policy import LinkPolicy
from .notebook_folding import NotebookFolding
from .notebook_helpers import (
    NotebookOutlineEntry,
    ParsedNotebook,
    RenderedNotebook,
    build_notebook_css as _build_notebook_css,
    clean_source as _clean_source,
    export_notebook_to_html,
    export_notebook_to_python,
    highlight_code as _highlight_code,
    parse_notebook_file,
    rasterize_svg_to_image,
    render_notebook,
)
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ViewerSearchBar
from .viewer_palette import viewer_palette
from ..in_window_feedback import notify_in_window

_log = logging.getLogger(__name__)

_NOTEBOOK_CSS = _build_notebook_css(False)

__all__ = [
    "NotebookPanel",
    "_build_notebook_css",
    "_clean_source",
    "_highlight_code",
]


def _notebook_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


class NotebookPanel(HtmlZoomMixin, BaseViewerPanel):
    """Panel providing rich offline preview for Jupyter Notebooks (.ipynb) with cell cards and outputs."""

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.NOTEBOOK]
    ASYNC_PARSE_THRESHOLD: int = 64 * 1024
    #: Cells are added to the page in slices of about this many characters of HTML.
    SLICE_CHARS: int = 8 * 1024
    #: Cells shown before the rest of a large notebook is rendered.
    FIRST_CELLS: int = 8
    SUPPORTED_EXTENSIONS = frozenset({".ipynb"})

    CAPABILITIES = (
        ViewerCapabilities.SEARCH
        | ViewerCapabilities.SEARCH_OPTIONS
        | ViewerCapabilities.ZOOM
        | ViewerCapabilities.EDIT_HANDOFF
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("NotebookPanel")

        self.filepath: str = ""
        self.async_parse_threshold: int = self.ASYNC_PARSE_THRESHOLD
        self._job = PanelJobSlot(self)
        self._is_large: bool = False
        self._folding = NotebookFolding()
        #: Distinguishes the pictures of cells that were rendered again.
        self._rerender_serial: int = 0

        self._parsed: Optional[ParsedNotebook] = None
        self._last_stats: Optional[tuple[int, int, int]] = None
        self._last_cards_html: Optional[str] = None
        self._outline_entries: list[NotebookOutlineEntry] = []
        self._show_code: bool = True
        self._show_outputs: bool = True
        self._error_state: Optional[tuple[str, str]] = None
        self._rendered_dark: Optional[bool] = None

        self._setup_ui()
        self._connect_signals()
        self._apply_theme()
        self.bind_theme(self._on_theme_changed)

    @property
    def is_loading(self) -> bool:
        return self._job.is_running or self._filler.is_running

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("NotebookErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Top Header Status Card & Controls
        self.header_card = QFrame(self)
        self.header_card.setObjectName("NotebookHeaderCard")
        hc_layout = QHBoxLayout(self.header_card)
        hc_layout.setContentsMargins(*insets("xl", "md"))
        hc_layout.setSpacing(space("md"))

        self.kernel_badge = QLabel(self.header_card)
        hc_layout.addWidget(self.kernel_badge)

        self.stats_label = QLabel("", self.header_card)
        hc_layout.addWidget(self.stats_label)

        hc_layout.addStretch(1)

        self.btn_toggle_outline = QPushButton(tr("Outline"), self.header_card)
        self.btn_toggle_outline.setCheckable(True)
        self.btn_toggle_outline.setChecked(True)
        self.btn_toggle_outline.setToolTip(tr("Show or hide the cell outline sidebar"))
        hc_layout.addWidget(self.btn_toggle_outline)

        self.btn_toggle_code = QPushButton(tr("Code"), self.header_card)
        self.btn_toggle_code.setCheckable(True)
        self.btn_toggle_code.setChecked(True)
        self.btn_toggle_code.setToolTip(tr("Show or hide code cell inputs"))
        hc_layout.addWidget(self.btn_toggle_code)

        self.btn_toggle_outputs = QPushButton(tr("Outputs"), self.header_card)
        self.btn_toggle_outputs.setCheckable(True)
        self.btn_toggle_outputs.setChecked(True)
        self.btn_toggle_outputs.setToolTip(tr("Show or hide code cell outputs"))
        hc_layout.addWidget(self.btn_toggle_outputs)

        self.btn_export_py = QPushButton(tr("Export .py"), self.header_card)
        self.btn_export_py.setToolTip(tr("Export notebook as a Python script (.py)"))
        hc_layout.addWidget(self.btn_export_py)

        self.btn_export_html = QPushButton(tr("Export .html"), self.header_card)
        self.btn_export_html.setToolTip(tr("Export notebook as a standalone HTML document (.html)"))
        hc_layout.addWidget(self.btn_export_html)

        layout.addWidget(self.header_card)

        # 3. Splitter: Cell Outline Sidebar + Main Browser
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(True)

        self.outline_panel = QFrame(self.splitter)
        self.outline_panel.setObjectName("NotebookOutlinePanel")
        self.outline_panel.setMinimumWidth(160)
        self.outline_panel.setMaximumWidth(340)
        ol_layout = QVBoxLayout(self.outline_panel)
        ol_layout.setContentsMargins(*insets("md", "sm"))
        ol_layout.setSpacing(space("xs"))

        self.outline_title = QLabel(tr("Outline"), self.outline_panel)
        ol_layout.addWidget(self.outline_title)

        self.outline_tree = QTreeWidget(self.outline_panel)
        self.outline_tree.setHeaderHidden(True)
        self.outline_tree.setRootIsDecorated(False)
        self.outline_tree.setIndentation(12)
        ol_layout.addWidget(self.outline_tree, 1)

        self.browser = QTextBrowser(self.splitter)
        self.browser.document().setUndoRedoEnabled(False)
        self.browser.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._filler = HtmlFiller(self.browser)
        self._link_policy = LinkPolicy(
            self.browser, lambda: self.filepath, on_anchor=self._on_anchor_clicked)

        self.splitter.addWidget(self.outline_panel)
        self.splitter.addWidget(self.browser)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([220, 760])

        layout.addWidget(self.splitter, 1)

        # 4. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        layout.addWidget(self.search_bar)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        """Apply light/dark contrast stylesheets with paired background and foreground colors."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _notebook_is_dark()
            pal = viewer_palette()
            accent, on_accent = pal.accent, pal.on_accent
            btn_qss = (
                f"QPushButton {{ background: {pal.btn_bg}; color: {pal.body_fg}; border: 1px solid {pal.btn_border}; "
                f"border-radius: 5px; padding: 3px 9px; font-size: {font_px('caption')}px; }} "
                f"QPushButton:hover {{ background: {pal.btn_hover}; border-color: {accent}; }} "
                f"QPushButton:checked {{ background: {accent}; color: {on_accent}; border-color: {accent}; }}"
            )
            # The rendered notebook is document content and keeps its own page colours.
            browser_qss = (
                "QTextBrowser { border: none; background-color: #18181b; color: #e6edf3; }"
                if dark
                else "QTextBrowser { border: none; background-color: #f6f8fa; color: #24292e; }"
            )
            styles = [
                (self.error_banner, f"background-color: {pal.err_bg}; border-bottom: 1px solid {pal.err_border};"),
                (self.error_label, f"color: {pal.err_fg}; font-weight: 500; background: transparent;"),
                (
                    self.header_card,
                    f"QFrame#NotebookHeaderCard {{ background-color: {pal.header_bg}; color: {pal.title_fg}; "
                    f"border-bottom: 1px solid {pal.header_border}; padding: 4px; }}",
                ),
                (
                    self.kernel_badge,
                    f"background-color: {accent}; color: {on_accent}; font-weight: 600; "
                    f"border-radius: 4px; padding: 3px 8px; font-size: {font_px('caption')}px;",
                ),
                (
                    self.stats_label,
                    f"color: {pal.secondary_fg}; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;",
                ),
                (
                    self.outline_panel,
                    f"QFrame#NotebookOutlinePanel {{ background-color: {pal.card_bg}; "
                    f"border-right: 1px solid {pal.header_border}; }}",
                ),
                (
                    self.outline_title,
                    f"color: {pal.secondary_fg}; font-size: {font_px('caption')}px; font-weight: 700; background: transparent;",
                ),
                (
                    self.outline_tree,
                    f"QTreeWidget {{ background-color: {pal.card_bg}; color: {pal.body_fg}; border: none; "
                    f"font-size: {font_px('footnote')}px; }} "
                    "QTreeWidget::item { padding: 4px 6px; border-radius: 4px; } "
                    f"QTreeWidget::item:hover {{ background-color: {pal.btn_hover}; }} "
                    f"QTreeWidget::item:selected {{ background-color: {accent}; color: {on_accent}; }}",
                ),
                (self.browser, browser_qss),
            ]

            for btn in (
                self.btn_toggle_outline,
                self.btn_toggle_code,
                self.btn_toggle_outputs,
                self.btn_export_py,
                self.btn_export_html,
            ):
                styles.append((btn, btn_qss))

            for widget, style in styles:
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)

            if self._parsed is not None and self._rendered_dark != dark and not self._job.is_running:
                self._render_current_notebook()
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def _connect_signals(self) -> None:
        self.btn_toggle_outline.toggled.connect(self._set_outline_visible)
        self.btn_toggle_code.toggled.connect(self.set_show_code)
        self.btn_toggle_outputs.toggled.connect(self.set_show_outputs)
        self.btn_export_py.clicked.connect(self._on_export_python)
        self.btn_export_html.clicked.connect(self._on_export_html)
        self.outline_tree.itemClicked.connect(self._on_outline_item_clicked)
        self.browser.customContextMenuRequested.connect(self._show_context_menu)

        self._doc_search = DocumentSearch(self.search_bar, lambda: self.browser)
        self.search_bar.closed.connect(self._on_search_closed)

        find_sc = QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        find_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def _set_outline_visible(self, visible: bool) -> None:
        self.outline_panel.setVisible(bool(visible))

    def set_show_code(self, show: bool) -> None:
        """Toggle visibility of code cell inputs and re-render."""
        self._show_code = bool(show)
        self.btn_toggle_code.blockSignals(True)
        self.btn_toggle_code.setChecked(self._show_code)
        self.btn_toggle_code.blockSignals(False)
        if self._parsed is not None:
            self._render_current_notebook()

    def set_show_outputs(self, show: bool) -> None:
        """Toggle visibility of code cell outputs and re-render."""
        self._show_outputs = bool(show)
        self.btn_toggle_outputs.blockSignals(True)
        self.btn_toggle_outputs.setChecked(self._show_outputs)
        self.btn_toggle_outputs.blockSignals(False)
        if self._parsed is not None:
            self._render_current_notebook()

    def _on_outline_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        anchor = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(anchor, str) and anchor:
            self.browser.scrollToAnchor(anchor)

    def _populate_outline(self, entries: list[NotebookOutlineEntry]) -> None:
        self.outline_tree.clear()
        self._outline_entries = list(entries)
        for entry in entries:
            indent = "  " * max(0, entry.level - 1)
            prefix = "• " if entry.kind == "code" else ""
            item = QTreeWidgetItem([f"{indent}{prefix}{entry.title}"])
            item.setData(0, Qt.ItemDataRole.UserRole, entry.anchor)
            item.setToolTip(0, entry.title)
            self.outline_tree.addTopLevelItem(item)

    def _register_resources(self, rendered: RenderedNotebook) -> None:
        doc = self.browser.document()
        for cid, svg_bytes in rendered.svg_resources:
            img = rasterize_svg_to_image(svg_bytes)
            if img is not None and not img.isNull():
                doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(cid), img)
        for cid, raw_bytes in rendered.image_resources:
            img = QImage.fromData(raw_bytes)
            if not img.isNull():
                doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(cid), img)

    def _render_current_notebook(self) -> None:
        """Render the loaded notebook again, keeping the scroll position."""
        parsed = self._parsed
        if parsed is None:
            return
        dark = _notebook_is_dark()
        self._rendered_dark = dark
        if not self._is_large:
            self._show_rendered(self._render(parsed, dark), dark)
            return
        self._job.start(
            lambda context: self._render(parsed, dark, context),
            on_done=lambda rendered: self._show_rendered(rendered, dark),
        )

    def _render(
        self, parsed: ParsedNotebook, dark: bool, context: Optional[JobContext] = None
    ) -> RenderedNotebook:
        """Render *parsed* with the current options; safe on a worker thread."""
        return render_notebook(
            parsed,
            dark=dark,
            show_code=self._show_code,
            show_outputs=self._show_outputs,
            invalid_image_label=tr("[Invalid image data]"),
            folding=self._folding,
            check=context.check_and_yield if context is not None else lambda: None,
        )

    def _show_rendered(self, rendered: RenderedNotebook, dark: bool) -> None:
        self._last_cards_html = rendered.cards_html
        self._populate_outline(rendered.outline)
        slices, size = [""], 0
        for card in rendered.cards:
            if size and size + len(card) > self.SLICE_CHARS:
                slices.append("")
                size = 0
            slices[-1] += card
            size += len(card)
        css = _build_notebook_css(dark, cards=False)
        bar = self.browser.verticalScrollBar()
        position = bar.value()
        self._register_resources(rendered)
        self._filler.fill_slices(
            slices,
            lambda body: self.zoomed(f"<html><head>{css}</head><body>{body}</body></html>"),
            lambda: self._finish_rendering(position),
        )

    def _finish_rendering(self, position: int) -> None:
        if position:
            self.browser.verticalScrollBar().setValue(position)
        if self.search_bar.isVisible() and self.search_bar.search_text:
            self._doc_search.refresh()

    # -- folding -----------------------------------------------------------

    def _on_anchor_clicked(self, anchor: str) -> bool:
        cell = self._folding.toggle(anchor)
        if cell is None:
            return False
        if self._parsed is not None and cell < len(self._parsed.cells):
            self._refresh_cell(cell)
        return True

    def _refresh_cell(self, index: int) -> None:
        """Replace one cell on the page; the others stay as they are."""
        parsed = self._parsed
        if parsed is None:
            return
        first, following = self._cell_blocks(index)
        if self.is_loading or first is None:
            self._render_current_notebook()
            return
        single = ParsedNotebook(parsed.kernel_name, parsed.language, [parsed.cells[index]])
        rendered = self._render(single, bool(self._rendered_dark))
        self._rerender_serial += 1
        prefix = f"cid:nb{self._rerender_serial}-"
        for resources in (rendered.svg_resources, rendered.image_resources):
            resources[:] = [(cid.replace("cid:nb-", prefix), data) for cid, data in resources]
        self._register_resources(rendered)

        position = self.browser.verticalScrollBar().value()
        cursor = QTextCursor(self.browser.document())
        cursor.setPosition(first.position())
        if following is not None:
            cursor.setPosition(following.position() - 1, QTextCursor.MoveMode.KeepAnchor)
        else:
            cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self._filler.insert(cursor, rendered.cards_html.replace("cid:nb-", prefix))
        self.browser.verticalScrollBar().setValue(position)
        if self.search_bar.isVisible() and self.search_bar.search_text:
            self._doc_search.refresh()

    def _cell_blocks(self, index: int) -> tuple[Optional[QTextBlock], Optional[QTextBlock]]:
        """First block of the cell *index* and of the cell shown after it."""
        first: Optional[QTextBlock] = None
        block = self.browser.document().begin()
        while block.isValid():
            fragments = block.begin()
            names = [] if fragments.atEnd() else fragments.fragment().charFormat().anchorNames()
            number = next((int(n[8:]) for n in names if n.startswith("nb-cell-") and n[8:].isdecimal()), None)
            if number == index and first is None:
                first = block
            elif number is not None and number != index and first is not None:
                return first, block
            block = block.next()
        return first, None

    def set_all_collapsed(self, collapsed: bool) -> None:
        """Fold every cell to one line, or unfold all cells and outputs."""
        if self._parsed is None:
            return
        self._folding.collapsed = {cell.index for cell in self._parsed.cells} if collapsed else set()
        self._folding.expand_all_outputs = not collapsed
        self._render_current_notebook()

    def _show_context_menu(self, position: QPoint) -> None:
        menu = self.browser.createStandardContextMenu(position)
        menu.addSeparator()
        menu.addAction(tr("Expand All"), lambda: self.set_all_collapsed(False))
        menu.addAction(tr("Collapse All"), lambda: self.set_all_collapsed(True))
        menu.exec(self.browser.viewport().mapToGlobal(position))
        menu.deleteLater()

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()
        # A search must also find what is folded away.
        has_folds = bool(self._folding.collapsed) or "#nb-more-" in (self._last_cards_html or "")
        if self._parsed is not None and has_folds and not self._folding.expand_all_outputs:
            self.set_all_collapsed(False)

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Search *text* in the rendered content (counted, highlighted, wrapping)."""
        self._doc_search.search(text, forward)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def load(self, filepath: str, *, async_load: Optional[bool] = None) -> None:
        self._job.cancel()
        self._filler.cancel()
        self._folding = NotebookFolding()

        self.filepath = filepath
        self._is_loaded = True
        self._parsed = None
        self._last_stats = None
        self._last_cards_html = None
        self._outline_entries.clear()
        self._error_state = None
        self.error_banner.hide()
        self.kernel_badge.setText("")
        self.stats_label.setText("")
        self.outline_tree.clear()
        self.browser.clear()

        try:
            st = os.stat(filepath)
        except OSError:
            self._error_state = ("empty", "")
            self._show_error(tr("Notebook file is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._error_state = ("special", filepath)
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._error_state = ("empty", "")
            self._show_error(tr("Notebook file is empty or missing."))
            return

        if st.st_size > self.MAX_RENDER_SIZE:
            size_detail = (
                f"{tr('Large File')} ({st.st_size / (1024 * 1024):.1f} {tr('MB')} "
                f"> {self.MAX_RENDER_SIZE / (1024 * 1024):.1f} {tr('MB')})"
            )
            self._error_state = ("parse_error", size_detail)
            self._show_error(safe_tr("Could not parse notebook file: %s", size_detail))
            return

        use_async = (
            async_load if async_load is not None else (st.st_size >= self.async_parse_threshold)
        )
        self._is_large = use_async
        if use_async:
            self.stats_label.setText(tr("Loading notebook…"))
            dark = _notebook_is_dark()

            def work(context: JobContext) -> tuple[ParsedNotebook, RenderedNotebook]:
                parsed = parse_notebook_file(filepath)
                if len(parsed.cells) > 2 * self.FIRST_CELLS:
                    first = ParsedNotebook(parsed.kernel_name, parsed.language, parsed.cells[:self.FIRST_CELLS])
                    context.publish((parsed, self._render(first, dark, context)))
                return parsed, self._render(parsed, dark, context)

            def show_first(result: tuple[ParsedNotebook, RenderedNotebook]) -> None:
                self._rendered_dark = dark
                self._show_rendered(result[1], dark)
                self._adopt(result[0])

            def show(result: tuple[ParsedNotebook, RenderedNotebook]) -> None:
                show_first(result)
                if _notebook_is_dark() != dark:  # the appearance changed meanwhile
                    self._render_current_notebook()

            self._job.start(work, on_partial=show_first, on_done=show, on_error=self._on_load_failed)
            return

        try:
            self._adopt(parse_notebook_file(filepath))
            self._render_current_notebook()
        except Exception as e:
            self._on_load_failed(e)

    def _on_load_failed(self, error: Exception) -> None:
        _log.warning("Failed to render notebook %s: %s", self.filepath, error)
        self.stats_label.setText("")
        self._error_state = ("parse_error", str(error))
        self._show_error(safe_tr("Could not parse notebook file: %s", str(error)))

    def _adopt(self, parsed: ParsedNotebook) -> None:
        self._parsed = parsed
        self.kernel_badge.setText(parsed.kernel_name)
        self._last_stats = (len(parsed.cells), parsed.code_count, parsed.markdown_count)
        self.stats_label.setText(
            safe_tr("%d cells (%d code, %d markdown)", *self._last_stats)
        )

    def export_to_python(self, dest_path: str) -> bool:
        """Write the loaded notebook as a percent-formatted Python script to *dest_path*."""
        if self._parsed is None:
            return False
        content = export_notebook_to_python(self._parsed)
        with open(dest_path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return True

    def export_to_html(self, dest_path: str) -> bool:
        """Write the loaded notebook as a standalone HTML document to *dest_path*."""
        if self._parsed is None:
            return False
        title = os.path.basename(self.filepath) if self.filepath else "Notebook"
        content = export_notebook_to_html(
            self._parsed,
            dark=_notebook_is_dark(),
            show_code=self._show_code,
            show_outputs=self._show_outputs,
            title=title,
        )
        with open(dest_path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return True

    def _default_export_name(self, ext: str) -> str:
        if not self.filepath:
            return f"notebook{ext}"
        stem, own = os.path.splitext(self.filepath)
        if own.lower() == ext:  # never suggest the script that is being viewed
            stem += "-export"
        return f"{stem}{ext}"

    def _on_export_python(self) -> None:
        if self._parsed is None:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Notebook as Python Script"),
            self._default_export_name(".py"),
            tr("Python Files (*.py)"),
        )
        if not dest:
            return
        try:
            self.export_to_python(dest)
            notify_in_window(self, tr("Notebook exported successfully."))
        except Exception as exc:
            QMessageBox.warning(self, tr("Error"), safe_tr("Failed to export notebook: %s", str(exc)))

    def _on_export_html(self) -> None:
        if self._parsed is None:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Notebook as HTML"),
            self._default_export_name(".html"),
            tr("HTML Files (*.html *.htm)"),
        )
        if not dest:
            return
        try:
            self.export_to_html(dest)
            notify_in_window(self, tr("Notebook exported successfully."))
        except Exception as exc:
            QMessageBox.warning(self, tr("Error"), safe_tr("Failed to export notebook: %s", str(exc)))

    def render_zoomed(self) -> None:
        self._render_current_notebook()

    def cleanup(self) -> None:
        self._job.cancel()
        self._filler.cancel()
        self._folding = NotebookFolding()
        super().cleanup()
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.browser.clear()
        self.outline_tree.clear()
        self.kernel_badge.setText("")
        self.stats_label.setText("")
        self._parsed = None
        self._last_stats = None
        self._last_cards_html = None
        self._outline_entries.clear()
        self._error_state = None

    def text_parts(self) -> Iterator[str]:
        for cell in self._parsed.cells if self._parsed is not None else ():  # folded cells too
            yield cell.source

    def summary_lines(self) -> list[str]:
        return [self.stats_label.text()]

    def retranslate_ui(self) -> None:
        self.btn_toggle_outline.setText(tr("Outline"))
        self.btn_toggle_outline.setToolTip(tr("Show or hide the cell outline sidebar"))
        self.btn_toggle_code.setText(tr("Code"))
        self.btn_toggle_code.setToolTip(tr("Show or hide code cell inputs"))
        self.btn_toggle_outputs.setText(tr("Outputs"))
        self.btn_toggle_outputs.setToolTip(tr("Show or hide code cell outputs"))
        self.btn_export_py.setText(tr("Export .py"))
        self.btn_export_py.setToolTip(tr("Export notebook as a Python script (.py)"))
        self.btn_export_html.setText(tr("Export .html"))
        self.btn_export_html.setToolTip(tr("Export notebook as a standalone HTML document (.html)"))
        self.outline_title.setText(tr("Outline"))
        self.search_bar.retranslate_ui()
        if self._last_stats is not None:
            self.stats_label.setText(
                safe_tr("%d cells (%d code, %d markdown)", *self._last_stats)
            )
        if self._error_state is not None:
            kind, detail = self._error_state
            if kind == "empty":
                self._show_error(tr("Notebook file is empty or missing."))
            elif kind == "special":
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", detail))
            elif kind == "parse_error":
                self._show_error(safe_tr("Could not parse notebook file: %s", detail))
