"""NotebookPanel — Native Jupyter Notebook (.ipynb) offline viewer with syntax highlighting and output cards."""
from __future__ import annotations

import html
import json
import logging
import os
import re
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from .base_panel import BaseViewerPanel
from .search_bar import ViewerSearchBar

_log = logging.getLogger(__name__)

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")

_NOTEBOOK_CSS = """
<style>
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 14px;
    line-height: 1.6;
    color: #24292e;
    background-color: #f6f8fa;
    padding: 20px;
    margin: 0;
}
.cell-container {
    background: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 16px;
    max-width: 920px;
    margin-left: auto;
    margin-right: auto;
    box-shadow: 0 1px 2px rgba(0,0,0,0.04);
}
.prompt-in {
    color: #0969da;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    font-weight: 600;
    margin-bottom: 4px;
}
.prompt-out {
    color: #cf222e;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    font-weight: 600;
    margin-top: 8px;
    margin-bottom: 4px;
}
.code-block {
    background-color: #f6f8fa;
    border: 1px solid #e1e4e8;
    border-radius: 6px;
    padding: 12px 14px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 13px;
    line-height: 1.45;
    overflow: auto;
    margin: 4px 0 8px 0;
}
.output-stream {
    background-color: #ffffff;
    border-left: 3px solid #0969da;
    padding: 6px 12px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    color: #24292e;
    margin: 4px 0;
}
.output-error {
    background-color: #fff8f7;
    border-left: 3px solid #cf222e;
    padding: 8px 12px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    color: #cf222e;
    margin: 4px 0;
}
.output-img {
    max-width: 100%;
    height: auto;
    margin: 8px 0;
    border: 1px solid #e1e4e8;
    border-radius: 4px;
}
table {
    border-collapse: collapse;
    margin: 8px 0;
    font-size: 13px;
}
th, td {
    border: 1px solid #d0d7de;
    padding: 6px 10px;
    text-align: left;
}
th {
    background-color: #f6f8fa;
    font-weight: 600;
}
table.dataframe {
    border-collapse: collapse;
    margin: 10px 0;
    font-size: 13px;
    border: 1px solid #d0d7de;
}
table.dataframe th, table.dataframe td {
    padding: 6px 12px;
    border: 1px solid #e1e4e8;
}
table.dataframe th {
    background-color: #f6f8fa;
    font-weight: 600;
}
table.dataframe tbody tr:nth-child(even) {
    background-color: #fcfcfc;
}
.output-raw {
    background-color: #f6f8fa;
    border: 1px solid #e1e4e8;
    border-radius: 6px;
    padding: 12px 14px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 13px;
    line-height: 1.45;
}
blockquote {
    border-left: 3px solid #d0d7de;
    color: #57606a;
    padding-left: 12px;
    margin: 8px 0;
}
/* Pygments syntax token styles */
.k { color: #cf222e; font-weight: 600; }
.nf { color: #8250df; font-weight: 600; }
.s, .s2, .s1 { color: #0a3069; }
.mi, .mf { color: #0550ae; }
.c, .c1 { color: #6e7781; font-style: italic; }
.o { color: #cf222e; }
.nb { color: #953800; }
</style>
"""


def _clean_source(source: Any) -> str:
    """Normalize notebook cell source (list of lines or single string)."""
    if isinstance(source, list):
        return "".join(source)
    return str(source or "")


def _highlight_code(code_str: str, lang: str = "python") -> str:
    """Highlight code string using Pygments if available."""
    try:
        import pygments
        from pygments.lexers import get_lexer_by_name
        from pygments.formatters import HtmlFormatter

        lexer = get_lexer_by_name(lang, stripall=True)
        formatter = HtmlFormatter(nowrap=True)
        return pygments.highlight(code_str, lexer, formatter)
    except Exception:
        return html.escape(code_str)


class NotebookPanel(BaseViewerPanel):
    """Panel providing rich offline preview for Jupyter Notebooks (.ipynb) with cell cards and outputs."""

    SUPPORTED_EXTENSIONS = frozenset({".ipynb"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("NotebookPanel")

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("NotebookErrorBanner")
        self.error_banner.setStyleSheet("background-color: #ffebe9; border-bottom: 1px solid #ff8182;")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(12, 6, 12, 6)
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #cf222e; font-weight: 500;")
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Top Header Status Card
        header_card = QFrame(self)
        header_card.setStyleSheet("background-color: #f6f8fa; border-bottom: 1px solid #d0d7de; padding: 4px;")
        hc_layout = QHBoxLayout(header_card)
        hc_layout.setContentsMargins(16, 8, 16, 8)
        hc_layout.setSpacing(12)

        self.kernel_badge = QLabel(header_card)
        self.kernel_badge.setStyleSheet(
            "background-color: #da3633; color: white; font-weight: 600; "
            "border-radius: 4px; padding: 3px 8px; font-size: 11px;"
        )
        hc_layout.addWidget(self.kernel_badge)

        self.stats_label = QLabel("", header_card)
        self.stats_label.setStyleSheet("color: #57606a; font-size: 12px; font-weight: 500;")
        hc_layout.addWidget(self.stats_label)

        hc_layout.addStretch(1)
        layout.addWidget(header_card)

        # 3. Main Browser
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet("QTextBrowser { border: none; background-color: #f6f8fa; }")
        layout.addWidget(self.browser, 1)

        # 4. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        layout.addWidget(self.search_bar)

    def _connect_signals(self) -> None:
        self.search_bar.search_text_changed.connect(lambda t: self._find_text(t, forward=True))
        self.search_bar.find_next_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=True)
        )
        self.search_bar.find_prev_requested.connect(
            lambda: self._find_text(self.search_bar.search_input.text(), forward=False)
        )
        self.search_bar.closed.connect(self._on_search_closed)

        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._on_search_closed)

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self.browser.setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        if not text:
            self.search_bar.set_match_info(0, 0)
            return

        flags = QTextDocument.FindFlag(0)
        if not forward:
            flags |= QTextDocument.FindFlag.FindBackward

        found = self.browser.find(text, flags)
        if not found:
            cursor = self.browser.textCursor()
            if forward:
                cursor.movePosition(cursor.MoveOperation.Start)
            else:
                cursor.movePosition(cursor.MoveOperation.End)
            self.browser.setTextCursor(cursor)
            found = self.browser.find(text, flags)

        if found:
            self.search_bar.set_match_info(1, 1)
        else:
            self.search_bar.set_match_info(0, 0)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def load(self, filepath: str) -> None:
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.browser.clear()

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("Notebook file is empty or missing."))
            return

        try:
            with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                nb = json.load(f)

            meta = nb.get("metadata", {})
            lang_info = meta.get("language_info", {})
            lang_name = lang_info.get("name", "python")
            kernel_name = meta.get("kernelspec", {}).get("display_name") or lang_name.upper()

            self.kernel_badge.setText(kernel_name)

            cells = nb.get("cells", [])
            code_count = sum(1 for c in cells if c.get("cell_type") == "code")
            md_count = sum(1 for c in cells if c.get("cell_type") == "markdown")
            self.stats_label.setText(
                tr("%d cells (%d code, %d markdown)") % (len(cells), code_count, md_count)
            )

            self._last_stats = (len(cells), code_count, md_count)
            cards_html = []
            for idx, cell in enumerate(cells, start=1):
                cell_type = cell.get("cell_type", "code")
                src = _clean_source(cell.get("source", ""))

                if cell_type == "markdown":
                    md_html = self._render_markdown_cell(src)
                    cards_html.append(f'<div class="cell-container">{md_html}</div>')
                elif cell_type == "code":
                    code_card = self._render_code_cell(cell, lang_name)
                    cards_html.append(f'<div class="cell-container">{code_card}</div>')
                elif cell_type == "raw":
                    cards_html.append(
                        f'<div class="cell-container"><div class="output-raw"><pre><code>{html.escape(src)}</code></pre></div></div>'
                    )

            full_html = f"<html><head>{_NOTEBOOK_CSS}</head><body>{''.join(cards_html)}</body></html>"
            self.browser.setHtml(full_html)

        except Exception as e:
            _log.warning("Failed to render notebook %s: %s", filepath, e)
            self._show_error(tr("Could not parse notebook file: %s") % str(e))

    def _render_markdown_cell(self, src: str) -> str:
        try:
            import markdown

            return markdown.markdown(
                src,
                extensions=["extra", "tables", "fenced_code"],
            )
        except Exception:
            return f"<p>{html.escape(src).replace(chr(10), '<br/>')}</p>"

    def _render_code_cell(self, cell: dict[str, Any], lang: str) -> str:
        src = _clean_source(cell.get("source", ""))
        exec_count = cell.get("execution_count")
        count_tag = f"[{exec_count}]" if exec_count is not None else "[ ]"

        highlighted = _highlight_code(src, lang)

        parts = [
            f'<div class="prompt-in">In {count_tag}:</div>',
            f'<div class="code-block"><pre><code>{highlighted}</code></pre></div>',
        ]

        outputs = cell.get("outputs", [])
        if outputs:
            parts.append(f'<div class="prompt-out">Out {count_tag}:</div>')
            for out in outputs:
                parts.append(self._render_output_item(out))

        return "".join(parts)

    def _render_output_item(self, out: dict[str, Any]) -> str:
        out_type = out.get("output_type", "")

        if out_type == "stream":
            text = _clean_source(out.get("text", ""))
            clean_text = _ANSI_ESCAPE_RE.sub("", text)
            return f'<div class="output-stream"><pre>{html.escape(clean_text)}</pre></div>'

        if out_type in ("execute_result", "display_data"):
            data = out.get("data", {})
            if "image/svg+xml" in data:
                import urllib.parse
                svg_code = _clean_source(data["image/svg+xml"])
                encoded_svg = urllib.parse.quote(svg_code)
                return f'<p><img class="output-img" src="data:image/svg+xml;utf8,{encoded_svg}"/></p>'
            if "image/png" in data:
                b64 = _clean_source(data["image/png"]).strip().replace("\n", "").replace("\r", "")
                return f'<p><img class="output-img" src="data:image/png;base64,{b64}"/></p>'
            if "image/jpeg" in data:
                b64 = _clean_source(data["image/jpeg"]).strip().replace("\n", "").replace("\r", "")
                return f'<p><img class="output-img" src="data:image/jpeg;base64,{b64}"/></p>'
            if "text/html" in data:
                html_snippet = _clean_source(data["text/html"])
                return f'<div class="output-html">{html_snippet}</div>'
            if "text/plain" in data:
                plain_text = _clean_source(data["text/plain"])
                clean_text = _ANSI_ESCAPE_RE.sub("", plain_text)
                return f'<div class="output-stream"><pre>{html.escape(clean_text)}</pre></div>'

        if out_type == "error":
            traceback = out.get("traceback", [])
            clean_tb = "\n".join(_ANSI_ESCAPE_RE.sub("", line) for line in traceback)
            return f'<div class="output-error"><pre>{html.escape(clean_tb)}</pre></div>'

        return ""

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
        self.browser.clear()
        self.kernel_badge.setText("")
        self.stats_label.setText("")
        self._last_stats = None

    def retranslate_ui(self) -> None:
        if getattr(self, "_last_stats", None):
            self.stats_label.setText(
                tr("%d cells (%d code, %d markdown)") % self._last_stats
            )
