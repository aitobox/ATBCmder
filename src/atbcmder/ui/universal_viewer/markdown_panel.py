"""MarkdownPanel — Native rich text, source preview, and outline sidebar for Markdown files."""
from __future__ import annotations

import html
import logging
import os
import re
import sys
from typing import Any, Optional

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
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
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from .base_panel import BaseViewerPanel
from .search_bar import ViewerSearchBar

_log = logging.getLogger(__name__)

_MARKDOWN_CSS = """
<style>
body {
    font-size: 14px;
    line-height: 1.6;
    color: #24292e;
    background-color: #f6f8fa;
    padding: 24px;
    margin: 0;
}
.markdown-body {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    padding: 32px 40px;
    margin: 0 auto;
    max-width: 880px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.06);
}
h1, h2, h3, h4, h5, h6 {
    color: #1f2328;
    margin-top: 24px;
    margin-bottom: 14px;
    font-weight: 600;
}
h1 { font-size: 2em; border-bottom: 1px solid #d0d7de; padding-bottom: 0.3em; }
h2 { font-size: 1.5em; border-bottom: 1px solid #d0d7de; padding-bottom: 0.3em; }
h3 { font-size: 1.25em; }
h4 { font-size: 1em; }
p {
    margin-top: 0;
    margin-bottom: 16px;
}
code {
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: 0.9em;
    background-color: #f6f8fa;
    padding: 2px 6px;
    border-radius: 4px;
    border: 1px solid #eaecef;
}
pre {
    background-color: #f6f8fa;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 16px;
    overflow: auto;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
    font-size: 13px;
    line-height: 1.45;
}
pre code {
    background: transparent;
    padding: 0;
    border: 0;
}
ul, ol {
    margin-top: 0;
    margin-bottom: 16px;
    padding-left: 2em;
}
li {
    margin-bottom: 4px;
}
table {
    border-collapse: collapse;
    width: 100%;
    margin-top: 12px;
    margin-bottom: 16px;
}
th, td {
    border: 1px solid #d0d7de;
    padding: 8px 12px;
    text-align: left;
}
th {
    background-color: #f6f8fa;
    font-weight: 600;
}
tr:nth-child(even) td {
    background-color: #fcfcfc;
}
blockquote {
    border-left: 4px solid #d0d7de;
    padding: 4px 16px;
    color: #57606a;
    margin: 16px 0;
    background-color: #f6f8fa;
}
hr {
    border: 0;
    height: 1px;
    background-color: #d0d7de;
    margin: 24px 0;
}
img {
    max-width: 100%;
    height: auto;
    border-radius: 4px;
}
a {
    color: #0969da;
    text-decoration: none;
}
</style>
"""


class MarkdownPanel(BaseViewerPanel):
    """Rich viewer for Markdown files supporting styled HTML preview, raw source, and outline tree sidebar."""

    # Conversion and layout run on the GUI thread; larger files open in TextPanel.
    MAX_RENDER_SIZE: int = 5 * 1024 * 1024

    SUPPORTED_EXTENSIONS = frozenset({".md", ".markdown"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MarkdownPanel")

        self._raw_content: str = ""
        self._rendered_html: str = ""
        self._is_preview_mode: bool = True
        self._outline_items: list[QTreeWidgetItem] = []

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Top toolbar / status bar
        top_bar = QFrame(self)
        top_bar.setStyleSheet("background-color: #f6f8fa; border-bottom: 1px solid #d0d7de;")
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(8, 4, 12, 4)
        tb_layout.setSpacing(8)

        outline_text = tr("Outline (⌥O)") if sys.platform == "darwin" else tr("Outline (Alt+O)")
        outline_tip = tr("Toggle Document Outline Sidebar (⌥O)") if sys.platform == "darwin" else tr("Toggle Document Outline Sidebar (Alt+O)")
        self.btn_toggle_outline = QPushButton(outline_text, top_bar)
        self.btn_toggle_outline.setCheckable(True)
        self.btn_toggle_outline.setChecked(True)
        self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(outline_tip))
        tb_layout.addWidget(self.btn_toggle_outline)

        self.info_label = QLabel("", top_bar)
        self.info_label.setStyleSheet("color: #57606a; font-size: 12px; font-weight: 500;")
        tb_layout.addWidget(self.info_label)
        tb_layout.addStretch(1)

        mode_text = tr("Source (⌘⇧V)") if sys.platform == "darwin" else tr("Source (Ctrl+Shift+V)")
        self.btn_toggle_mode = QPushButton(mode_text, top_bar)
        self.btn_toggle_mode.setToolTip(tr("Toggle between rendered preview and raw Markdown source"))
        tb_layout.addWidget(self.btn_toggle_mode)

        layout.addWidget(top_bar)

        # 2. Main Horizontal Splitter (Outline Sidebar | Content Area)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter, 1)

        # Left: Outline Sidebar Frame
        self.outline_frame = QFrame(self.splitter)
        self.outline_frame.setStyleSheet("background-color: #f6f8fa; border-right: 1px solid #d0d7de;")
        outline_layout = QVBoxLayout(self.outline_frame)
        outline_layout.setContentsMargins(6, 6, 6, 6)
        outline_layout.setSpacing(6)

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
        self.outline_tree.setStyleSheet(
            "QTreeWidget { background: #ffffff; border: 1px solid #d0d7de; border-radius: 4px; } "
            "QTreeWidget::item { padding: 3px 0; } "
            "QTreeWidget::item:selected { background-color: #0969da; color: white; }"
        )
        outline_layout.addWidget(self.outline_tree, 1)

        # Empty outline state label
        self.empty_outline_lbl = QLabel(tr("(No outline headings)"), self.outline_frame)
        self.empty_outline_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_outline_lbl.setStyleSheet("color: #8c959f; font-size: 12px; padding: 20px 0;")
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

    def _on_browser_anchor_clicked(self, url: QUrl) -> None:
        scheme = url.scheme().lower()
        if scheme in ("http", "https", "mailto"):
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)
        elif url.fragment():
            self.browser.scrollToAnchor(url.fragment())
        elif scheme == "file" or not scheme:
            local_path = url.toLocalFile() if scheme == "file" else url.toString()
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
        if self._is_preview_mode:
            self.stack.setCurrentIndex(0)
            self.btn_toggle_mode.setText(tr("Source (⌘⇧V)") if sys.platform == "darwin" else tr("Source (Ctrl+Shift+V)"))
        else:
            self.stack.setCurrentIndex(1)
            self.btn_toggle_mode.setText(tr("Preview (⌘⇧V)") if sys.platform == "darwin" else tr("Preview (Ctrl+Shift+V)"))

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
        self.filepath = filepath
        self._is_loaded = True
        self.browser.clear()
        self.source_edit.clear()
        self.outline_tree.clear()
        self._outline_items.clear()
        self.outline_filter_edit.clear()

        if not os.path.exists(filepath):
            self.info_label.setText(tr("File does not exist."))
            return

        try:
            from ...utils.encoding_utils import detect_text_encoding
            with open(filepath, "rb") as f:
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

            full_html = (
                f"<html><head>{_MARKDOWN_CSS}</head>"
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
            self.info_label.setText(
                safe_tr("%d lines, %d words, %d headings", lines, words, headings_count)
            )

            # Default to preview
            self._is_preview_mode = True
            self.stack.setCurrentIndex(0)
            self.btn_toggle_mode.setText(tr("Source (Ctrl+Shift+V)"))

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
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.outline_filter_edit.clear()
        self.browser.clear()
        self.source_edit.clear()
        self.outline_tree.clear()
        self._outline_items.clear()
        self._raw_content = ""
        self._rendered_html = ""
        self.info_label.setText("")

    def retranslate_ui(self) -> None:
        if sys.platform == "darwin":
            self.btn_toggle_outline.setText(tr("Outline (⌥O)"))
            self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Document Outline Sidebar (⌥O)")))
            self.outline_filter_edit.setPlaceholderText(tr("Filter headings..."))
            self.empty_outline_lbl.setText(tr("(No outline headings)"))
            if self._is_preview_mode:
                self.btn_toggle_mode.setText(tr("Source (⌘⇧V)"))
            else:
                self.btn_toggle_mode.setText(tr("Preview (⌘⇧V)"))
        else:
            self.btn_toggle_outline.setText(tr("Outline (Alt+O)"))
            self.btn_toggle_outline.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Document Outline Sidebar (Alt+O)")))
            self.outline_filter_edit.setPlaceholderText(tr("Filter headings..."))
            self.empty_outline_lbl.setText(tr("(No outline headings)"))
            if self._is_preview_mode:
                self.btn_toggle_mode.setText(tr("Source (Ctrl+Shift+V)"))
            else:
                self.btn_toggle_mode.setText(tr("Preview (Ctrl+Shift+V)"))
