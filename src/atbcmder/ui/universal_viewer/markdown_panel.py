"""MarkdownPanel — Native rich text, source preview, and outline sidebar for Markdown files."""
from __future__ import annotations

import html
import io
import logging
import os
import re
import stat
import sys
import warnings
from typing import Any, BinaryIO, Optional

from PySide6.QtCore import QEvent, QUrl, Qt
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .search_bar import ViewerSearchBar
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)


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


def _build_markdown_css(is_dark: bool) -> str:
    """Build theme-aware stylesheet for rendered Markdown preview."""
    if is_dark:
        body_fg = "#e6edf3"
        body_bg = "#161b22"
        card_bg = "#1c222b"
        card_border = "#30363d"
        heading_fg = "#f0f6fc"
        code_bg = "#262c36"
        code_border = "#3d444d"
        row_even_bg = "#21262e"
        quote_fg = "#9da7b3"
        quote_bg = "#21262e"
        quote_border = "#3d4b60"
        link_fg = "#58a6ff"
    else:
        body_fg = "#24292e"
        body_bg = "#f6f8fa"
        card_bg = "#ffffff"
        card_border = "#d0d7de"
        heading_fg = "#1f2328"
        code_bg = "#f6f8fa"
        code_border = "#eaecef"
        row_even_bg = "#fcfcfc"
        quote_fg = "#57606a"
        quote_bg = "#f6f8fa"
        quote_border = "#d0d7de"
        link_fg = "#0969da"

    return f"""
<style>
body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {body_fg};
    background-color: {body_bg};
    padding: 24px;
    margin: 0;
}}
.markdown-body {{
    background-color: {card_bg};
    color: {body_fg};
    border: 1px solid {card_border};
    border-radius: 8px;
    padding: 32px 40px;
    margin: 0 auto;
    max-width: 880px;
}}
h1, h2, h3, h4, h5, h6 {{
    color: {heading_fg};
    margin-top: 24px;
    margin-bottom: 14px;
    font-weight: 600;
}}
h1 {{ font-size: 2em; border-bottom: 1px solid {card_border}; padding-bottom: 0.3em; }}
h2 {{ font-size: 1.5em; border-bottom: 1px solid {card_border}; padding-bottom: 0.3em; }}
h3 {{ font-size: 1.25em; }}
h4 {{ font-size: 1em; }}
p {{
    margin-top: 0;
    margin-bottom: 16px;
}}
code {{
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: 0.9em;
    color: {body_fg};
    background-color: {code_bg};
    padding: 2px 6px;
    border-radius: 4px;
    border: 1px solid {code_border};
}}
pre {{
    background-color: {code_bg};
    color: {body_fg};
    border: 1px solid {card_border};
    border-radius: 6px;
    padding: 16px;
    overflow: auto;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: {font_px('body')}px;
    line-height: 1.45;
}}
pre code {{
    background: transparent;
    color: {body_fg};
    padding: 0;
    border: 0;
}}
ul, ol {{
    margin-top: 0;
    margin-bottom: 16px;
    padding-left: 2em;
}}
li {{
    margin-bottom: 4px;
}}
table {{
    border-collapse: collapse;
    width: 100%;
    margin-top: 12px;
    margin-bottom: 16px;
}}
th, td {{
    border: 1px solid {card_border};
    color: {body_fg};
    padding: 8px 12px;
    text-align: left;
}}
th {{
    background-color: {code_bg};
    color: {heading_fg};
    font-weight: 600;
}}
tr:nth-child(even) td {{
    background-color: {row_even_bg};
}}
blockquote {{
    border-left: 4px solid {quote_border};
    padding: 4px 16px;
    color: {quote_fg};
    margin: 16px 0;
    background-color: {quote_bg};
}}
hr {{
    border: 0;
    height: 1px;
    background-color: {card_border};
    margin: 24px 0;
}}
img {{
    max-width: 100%;
    height: auto;
    border-radius: 4px;
}}
a {{
    color: {link_fg};
    text-decoration: none;
}}
</style>
"""


_MARKDOWN_CSS = _build_markdown_css(False)


def _mode_button_text(preview_mode: bool) -> str:
    """Return platform-aware toggle button label for preview/source mode."""
    if preview_mode:
        return tr("Source (⌘⇧V)") if sys.platform == "darwin" else tr("Source (Ctrl+Shift+V)")
    return tr("Preview (⌘⇧V)") if sys.platform == "darwin" else tr("Preview (Ctrl+Shift+V)")


class MarkdownPanel(BaseViewerPanel):
    """Rich viewer for Markdown files supporting styled HTML preview, raw source, and outline tree sidebar."""

    # Conversion and layout run on the GUI thread; larger files open in TextPanel.
    MAX_RENDER_SIZE: int = 5 * 1024 * 1024

    SUPPORTED_EXTENSIONS = frozenset({".md", ".markdown"})

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MarkdownPanel")

        self._raw_content: str = ""
        self._raw_html_body: str = ""
        self._rendered_html: str = ""
        self._is_preview_mode: bool = True
        self._outline_items: list[QTreeWidgetItem] = []
        self._stats_info: Optional[tuple[int, int, int]] = None
        self._updating_theme: bool = False
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        # The application palette is updated synchronously by ThemeManager; the widget's
        # own palette may still be the previous appearance while theme_changed is delivered.
        app = QApplication.instance()
        return app is not None and app.palette().window().color().lightness() < 128

    def _apply_theme(self) -> None:
        """Apply paired theme foreground/background colors across toolbar, outline, and preview."""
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
            if self._raw_html_body:
                sb = self.browser.verticalScrollBar()
                scroll_val = sb.value()
                css = _build_markdown_css(dark)
                full_html = (
                    f"<html><head>{css}</head>"
                    f"<body><div class=\"markdown-body\">{self._raw_html_body}</div></body></html>"
                )
                self._rendered_html = full_html
                self.browser.setHtml(full_html)
                sb.setValue(scroll_val)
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

    def closeEvent(self, event) -> None:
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
        outline_tip = tr("Toggle Document Outline Sidebar (⌥O)") if sys.platform == "darwin" else tr("Toggle Document Outline Sidebar (Alt+O)")
        self.btn_toggle_outline = QPushButton(outline_text, self.top_bar)
        self.btn_toggle_outline.setCheckable(True)
        self.btn_toggle_outline.setChecked(True)
        self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(outline_tip))
        tb_layout.addWidget(self.btn_toggle_outline)

        self.info_label = QLabel("", self.top_bar)
        tb_layout.addWidget(self.info_label)
        tb_layout.addStretch(1)

        self.btn_toggle_mode = QPushButton(_mode_button_text(True), self.top_bar)
        self.btn_toggle_mode.setToolTip(tr("Toggle between rendered preview and raw Markdown source"))
        tb_layout.addWidget(self.btn_toggle_mode)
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

        # Outline filter input directly at top
        self.outline_filter_edit = QLineEdit(self.outline_frame)
        self.outline_filter_edit.setPlaceholderText(tr("Filter headings..."))
        self.outline_filter_edit.setClearButtonEnabled(True)
        outline_layout.addWidget(self.outline_filter_edit)

        # Outline tree widget
        self.outline_tree = QTreeWidget(self.outline_frame)
        self.outline_tree.setHeaderHidden(True)
        self.outline_tree.setAlternatingRowColors(True)
        self.outline_tree.setAnimated(True)
        self.outline_tree.setIndentation(14)
        outline_layout.addWidget(self.outline_tree, 1)

        # Empty outline state label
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

        # Main content stack
        self.stack = QStackedWidget(content_widget)
        content_layout.addWidget(self.stack, 1)

        # Preview: QTextBrowser
        self.browser = QTextBrowser(self.stack)
        self.browser.setOpenExternalLinks(False)
        self.browser.setOpenLinks(True)
        self.stack.addWidget(self.browser)

        # Source: QPlainTextEdit
        self.source_edit = QPlainTextEdit(self.stack)
        self.source_edit.setReadOnly(True)
        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(12)
        self.source_edit.setFont(mono_font)
        self.stack.addWidget(self.source_edit)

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
        self.outline_filter_edit.textChanged.connect(self._apply_outline_filter)
        self.outline_tree.itemClicked.connect(self._on_outline_item_clicked)

        self.browser.anchorClicked.connect(self._on_browser_anchor_clicked)
        self.search_bar.search_text_changed.connect(lambda t: self._find_text(t, forward=True))
        self.search_bar.find_next_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=True)
        )
        self.search_bar.find_prev_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=False)
        )
        self.search_bar.closed.connect(self._on_search_closed)

        # Shortcuts
        QShortcut(QKeySequence("Alt+O"), self, self._toggle_outline_shortcut)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self, self._toggle_mode)
        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    def _on_browser_anchor_clicked(self, url: QUrl) -> None:
        scheme = url.scheme().lower()
        if scheme in ("http", "https", "mailto"):
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)
            return

        if url.fragment():
            url_path = url.toLocalFile() if scheme == "file" else url.path()
            same_doc = not url_path or (
                self.filepath and os.path.abspath(url_path) == os.path.abspath(self.filepath)
            )
            if same_doc:
                self.browser.scrollToAnchor(url.fragment())
                return

        if scheme == "file" or not scheme:
            raw_path = url.toLocalFile() if scheme == "file" else (url.path() or url.toString())
            if not raw_path:
                return
            if not os.path.isabs(raw_path) and self.filepath:
                base_dir = os.path.dirname(os.path.abspath(self.filepath))
                local_path = os.path.normpath(os.path.join(base_dir, raw_path))
            else:
                local_path = raw_path
            if os.path.exists(local_path):
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(local_path))

    def zoom_in(self) -> None:
        if self._is_preview_mode:
            self.browser.zoomIn(1)
        else:
            self.source_edit.zoomIn(1)

    def zoom_out(self) -> None:
        if self._is_preview_mode:
            self.browser.zoomOut(1)
        else:
            self.source_edit.zoomOut(1)

    def reset_zoom(self) -> None:
        doc = self.browser.document()
        font = doc.defaultFont()
        font.setPointSize(14)
        doc.setDefaultFont(font)
        source_font = self.source_edit.font()
        source_font.setPointSize(12)
        self.source_edit.setFont(source_font)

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
        anchor_id = item.data(0, Qt.ItemDataRole.UserRole)
        heading_name = item.data(0, Qt.ItemDataRole.UserRole + 1)

        if self._is_preview_mode:
            if anchor_id:
                self.browser.scrollToAnchor(anchor_id)
        else:
            if heading_name:
                self._jump_to_source_heading(heading_name)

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

    def _toggle_mode(self) -> None:
        self._is_preview_mode = not self._is_preview_mode
        self.stack.setCurrentIndex(0 if self._is_preview_mode else 1)
        self.btn_toggle_mode.setText(_mode_button_text(self._is_preview_mode))

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        if self._is_preview_mode:
            self.browser.setFocus()
        else:
            self.source_edit.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        if not text:
            self.search_bar.set_match_info(0, 0)
            return

        flags = QTextDocument.FindFlag(0)
        if not forward:
            flags |= QTextDocument.FindFlag.FindBackward

        widget = self.browser if self._is_preview_mode else self.source_edit
        found = widget.find(text, flags)
        if not found:
            cursor = widget.textCursor()
            if forward:
                cursor.movePosition(cursor.MoveOperation.Start)
            else:
                cursor.movePosition(cursor.MoveOperation.End)
            widget.setTextCursor(cursor)
            found = widget.find(text, flags)

        if found:
            self.search_bar.set_match_info(1, 1)
        else:
            self.search_bar.set_match_info(0, 0)

    def load(self, filepath: str) -> None:
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self.browser.clear()
        self.source_edit.clear()
        self.outline_tree.clear()
        self._outline_items.clear()
        self.outline_filter_edit.clear()
        self._raw_content = ""
        self._raw_html_body = ""
        self._rendered_html = ""
        self._stats_info = None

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

        try:
            from ...utils.encoding_utils import detect_text_encoding
            with _open_regular_binary(filepath) as f:
                raw_bytes = f.read()
            codec, _ = detect_text_encoding(raw_bytes)
            content = raw_bytes.decode(codec, errors="replace")
            self._raw_content = content
            self.source_edit.setPlainText(content)

            # Convert markdown to HTML and extract TOC
            toc_tokens: list[dict[str, Any]] = []
            try:
                import markdown

                md = markdown.Markdown(
                    extensions=["extra", "tables", "fenced_code", "toc", "sane_lists"],
                )
                raw_html = md.convert(content)
                toc_tokens = getattr(md, "toc_tokens", [])
            except ImportError:
                raw_html = f"<pre>{html.escape(content)}</pre>"

            self._raw_html_body = raw_html
            css = _build_markdown_css(self._is_dark_theme())
            full_html = (
                f"<html><head>{css}</head>"
                f"<body><div class=\"markdown-body\">{raw_html}</div></body></html>"
            )
            self._rendered_html = full_html

            # Configure local base URL for relative images
            base_dir = os.path.dirname(os.path.abspath(filepath))
            self.browser.document().setBaseUrl(QUrl.fromLocalFile(base_dir + os.sep))
            self.browser.setHtml(full_html)

            # Populate outline tree
            self._build_outline(toc_tokens)

            # Stats
            words = len(re.findall(r"\b\w+\b", content))
            lines = content.count("\n") + 1
            headings_count = len(self._outline_items)
            self._stats_info = (lines, words, headings_count)
            self.info_label.setText(
                safe_tr("%d lines, %d words, %d headings", lines, words, headings_count)
            )

            # Default to preview
            self._is_preview_mode = True
            self.stack.setCurrentIndex(0)
            self.btn_toggle_mode.setText(_mode_button_text(True))

        except _SpecialFileError:
            self.info_label.setText(safe_tr("Skipped special file '%s': not a regular file", filepath))
        except Exception as e:
            _log.warning("Failed to render Markdown file %s: %s", filepath, e)
            self.source_edit.setPlainText(self._raw_content)
            self.stack.setCurrentIndex(1)
            self.info_label.setText(safe_tr("Error rendering: %s", str(e)))

    def _build_outline(self, tokens: list[dict[str, Any]]) -> None:
        self.outline_tree.setUpdatesEnabled(False)
        self.outline_tree.clear()
        self._outline_items.clear()

        def _add_nodes(tok_list: list[dict[str, Any]], parent_node: Any) -> None:
            for tok in tok_list:
                name = tok.get("name", "").strip()
                anchor_id = tok.get("id", "")
                item = QTreeWidgetItem(parent_node, [name])
                item.setToolTip(0, name)
                item.setData(0, Qt.ItemDataRole.UserRole, anchor_id)
                item.setData(0, Qt.ItemDataRole.UserRole + 1, name)
                self._outline_items.append(item)
                children = tok.get("children", [])
                if children:
                    _add_nodes(children, item)

        _add_nodes(tokens, self.outline_tree.invisibleRootItem())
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
        self._disconnect_theme_signal()
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.outline_filter_edit.clear()
        self.browser.clear()
        self.source_edit.clear()
        self.outline_tree.clear()
        self._outline_items.clear()
        self._raw_content = ""
        self._raw_html_body = ""
        self._rendered_html = ""
        self._stats_info = None
        self.info_label.setText("")

    def retranslate_ui(self) -> None:
        if sys.platform == "darwin":
            self.btn_toggle_outline.setText(tr("Outline (⌥O)"))
            self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Document Outline Sidebar (⌥O)")))
        else:
            self.btn_toggle_outline.setText(tr("Outline (Alt+O)"))
            self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Document Outline Sidebar (Alt+O)")))
        self.outline_filter_edit.setPlaceholderText(tr("Filter headings..."))
        self.empty_outline_lbl.setText(tr("(No outline headings)"))
        self.btn_toggle_mode.setText(_mode_button_text(self._is_preview_mode))
        self.btn_toggle_mode.setToolTip(tr("Toggle between rendered preview and raw Markdown source"))
        self.search_bar.retranslate_ui()
        if self._stats_info is not None:
            self.info_label.setText(
                safe_tr("%d lines, %d words, %d headings", *self._stats_info)
            )
