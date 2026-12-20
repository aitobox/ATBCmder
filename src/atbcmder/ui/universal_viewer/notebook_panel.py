"""NotebookPanel — Native Jupyter Notebook (.ipynb) offline viewer with syntax highlighting,
ANSI tracebacks, outline sidebar, cell/output toggles, and .py/.html export.
"""
from __future__ import annotations

import logging
import os
import stat
from typing import Optional

from PySide6.QtCore import QEvent, QThreadPool, QUrl, Qt
from PySide6.QtGui import QImage, QKeySequence, QShortcut, QTextDocument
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

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill
from atbcmder.ui.utils import _is_dark_mode
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .document_search import DocumentSearch
from .link_policy import LinkPolicy
from .notebook_helpers import (
    NotebookOutlineEntry,
    NotebookParseRunnable,
    NotebookParseSignals,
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
from .search_bar import ViewerSearchBar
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


class NotebookPanel(BaseViewerPanel):
    """Panel providing rich offline preview for Jupyter Notebooks (.ipynb) with cell cards and outputs."""

    MAX_RENDER_SIZE: int = 20 * 1024 * 1024
    ASYNC_PARSE_THRESHOLD: int = 64 * 1024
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
        self._load_generation: int = 0
        self._active_runnable: Optional[NotebookParseRunnable] = None
        self._pending_signals: dict[int, NotebookParseSignals] = {}

        self._parsed: Optional[ParsedNotebook] = None
        self._last_stats: Optional[tuple[int, int, int]] = None
        self._last_cards_html: Optional[str] = None
        self._outline_entries: list[NotebookOutlineEntry] = []
        self._show_code: bool = True
        self._show_outputs: bool = True
        self._error_state: Optional[tuple[str, str]] = None

        self._setup_ui()
        self._connect_signals()
        self._apply_theme()
        self.bind_theme(self._on_theme_changed)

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
        self._link_policy = LinkPolicy(self.browser, lambda: self.filepath)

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
            accent = accent_fill()
            if dark:
                btn_qss = (
                    f"QPushButton {{ background: #2c2c2e; color: #e5e5ea; border: 1px solid #48484e; "
                    f"border-radius: 5px; padding: 3px 9px; font-size: {font_px('caption')}px; }} "
                    "QPushButton:hover { background: #36363a; border-color: #62a8ff; } "
                    f"QPushButton:checked {{ background: {accent}; color: #ffffff; border-color: {accent}; }}"
                )
                styles = [
                    (self.error_banner, "background-color: #3d1b1e; border-bottom: 1px solid #a33b41;"),
                    (self.error_label, "color: #ff8a80; font-weight: 500; background: transparent;"),
                    (
                        self.header_card,
                        "QFrame#NotebookHeaderCard { background-color: #252528; color: #f5f5f7; "
                        "border-bottom: 1px solid #3a3a3c; padding: 4px; }",
                    ),
                    (
                        self.kernel_badge,
                        "background-color: #da3633; color: #ffffff; font-weight: 600; "
                        f"border-radius: 4px; padding: 3px 8px; font-size: {font_px('caption')}px;",
                    ),
                    (
                        self.stats_label,
                        f"color: #a7a7ad; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;",
                    ),
                    (
                        self.outline_panel,
                        "QFrame#NotebookOutlinePanel { background-color: #1f1f23; border-right: 1px solid #3a3a3c; }",
                    ),
                    (
                        self.outline_title,
                        f"color: #a7a7ad; font-size: {font_px('caption')}px; font-weight: 700; background: transparent;",
                    ),
                    (
                        self.outline_tree,
                        f"QTreeWidget {{ background-color: #1f1f23; color: #e5e5ea; border: none; "
                        f"font-size: {font_px('footnote')}px; }} "
                        "QTreeWidget::item { padding: 4px 6px; border-radius: 4px; } "
                        "QTreeWidget::item:hover { background-color: #2c2c30; } "
                        f"QTreeWidget::item:selected {{ background-color: {accent}; color: #ffffff; }}",
                    ),
                    (self.browser, "QTextBrowser { border: none; background-color: #18181b; color: #e6edf3; }"),
                ]
            else:
                btn_qss = (
                    f"QPushButton {{ background: #ffffff; color: #24292e; border: 1px solid #d0d7de; "
                    f"border-radius: 5px; padding: 3px 9px; font-size: {font_px('caption')}px; }} "
                    "QPushButton:hover { background: #eef2ff; border-color: #0969da; } "
                    "QPushButton:checked { background: #0969da; color: #ffffff; border-color: #0969da; }"
                )
                styles = [
                    (self.error_banner, "background-color: #ffebe9; border-bottom: 1px solid #ff8182;"),
                    (self.error_label, "color: #cf222e; font-weight: 500; background: transparent;"),
                    (
                        self.header_card,
                        "QFrame#NotebookHeaderCard { background-color: #f6f8fa; color: #24292e; "
                        "border-bottom: 1px solid #d0d7de; padding: 4px; }",
                    ),
                    (
                        self.kernel_badge,
                        "background-color: #da3633; color: #ffffff; font-weight: 600; "
                        f"border-radius: 4px; padding: 3px 8px; font-size: {font_px('caption')}px;",
                    ),
                    (
                        self.stats_label,
                        f"color: #57606a; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;",
                    ),
                    (
                        self.outline_panel,
                        "QFrame#NotebookOutlinePanel { background-color: #f6f8fa; border-right: 1px solid #d0d7de; }",
                    ),
                    (
                        self.outline_title,
                        f"color: #57606a; font-size: {font_px('caption')}px; font-weight: 700; background: transparent;",
                    ),
                    (
                        self.outline_tree,
                        f"QTreeWidget {{ background-color: #f6f8fa; color: #24292e; border: none; "
                        f"font-size: {font_px('footnote')}px; }} "
                        "QTreeWidget::item { padding: 4px 6px; border-radius: 4px; } "
                        "QTreeWidget::item:hover { background-color: #eaeef2; } "
                        "QTreeWidget::item:selected { background-color: #0969da; color: #ffffff; }",
                    ),
                    (self.browser, "QTextBrowser { border: none; background-color: #f6f8fa; color: #24292e; }"),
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

            if self._parsed is not None and getattr(self, "_rendered_dark", None) != dark:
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
        if self._parsed is None:
            return
        dark = _notebook_is_dark()
        self._rendered_dark = dark
        rendered = render_notebook(
            self._parsed,
            dark=dark,
            show_code=self._show_code,
            show_outputs=self._show_outputs,
            invalid_image_label=tr("[Invalid image data]"),
        )
        self._last_cards_html = rendered.cards_html
        self._populate_outline(rendered.outline)
        self._register_resources(rendered)

        css = _build_notebook_css(dark)
        full_html = f"<html><head>{css}</head><body>{rendered.cards_html}</body></html>"
        self.browser.setHtml(full_html)
        if hasattr(self, "_doc_search") and self.search_bar.isVisible() and self.search_bar.search_text:
            self._doc_search.refresh()

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Search *text* in the rendered content (counted, highlighted, wrapping)."""
        self._doc_search.search(text, forward)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _cancel_active_parse(self) -> None:
        if self._active_runnable is not None:
            self._active_runnable.cancel()
            self._active_runnable = None

    def load(self, filepath: str, *, async_load: Optional[bool] = None) -> None:
        self._load_generation += 1
        current_gen = self._load_generation
        self._cancel_active_parse()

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
        if use_async:
            self.stats_label.setText(tr("Loading notebook…"))
            runnable = NotebookParseRunnable(current_gen, filepath)
            self._active_runnable = runnable
            self._pending_signals[current_gen] = runnable.signals
            runnable.signals.finished.connect(self._on_async_parsed, Qt.ConnectionType.QueuedConnection)
            runnable.signals.failed.connect(self._on_async_failed, Qt.ConnectionType.QueuedConnection)
            QThreadPool.globalInstance().start(runnable)
            return

        try:
            parsed = parse_notebook_file(filepath)
            self._apply_parsed_notebook(parsed)
        except Exception as e:
            _log.warning("Failed to render notebook %s: %s", filepath, e)
            self._error_state = ("parse_error", str(e))
            self._show_error(safe_tr("Could not parse notebook file: %s", str(e)))

    def _on_async_parsed(self, generation: int, parsed: object) -> None:
        self._pending_signals.pop(generation, None)
        if generation != self._load_generation:
            return
        self._active_runnable = None
        if isinstance(parsed, ParsedNotebook):
            self._apply_parsed_notebook(parsed)

    def _on_async_failed(self, generation: int, kind: str, detail: str) -> None:
        self._pending_signals.pop(generation, None)
        if generation != self._load_generation:
            return
        self._active_runnable = None
        self._error_state = (kind, detail)
        self._show_error(safe_tr("Could not parse notebook file: %s", detail))

    def _apply_parsed_notebook(self, parsed: ParsedNotebook) -> None:
        self._parsed = parsed
        self.kernel_badge.setText(parsed.kernel_name)
        self._last_stats = (len(parsed.cells), parsed.code_count, parsed.markdown_count)
        self.stats_label.setText(
            safe_tr("%d cells (%d code, %d markdown)", *self._last_stats)
        )
        self._render_current_notebook()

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
        stem, _ = os.path.splitext(self.filepath)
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

    def zoom_in(self) -> None:
        self.browser.zoomIn(1)

    def zoom_out(self) -> None:
        self.browser.zoomOut(1)

    def reset_zoom(self) -> None:
        doc = self.browser.document()
        font = doc.defaultFont()
        font.setPointSize(14)
        doc.setDefaultFont(font)

    def cleanup(self) -> None:
        self._load_generation += 1
        self._cancel_active_parse()
        self._pending_signals.clear()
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
