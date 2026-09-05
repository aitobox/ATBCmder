"""DocumentPanel — Rich structured document viewer for DOCX, DOC, RTF, and ODT files."""
from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import zipfile
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QKeySequence, QShortcut, QTextDocument

from atbcmder.core.i18n import tr
from .base_panel import BaseViewerPanel
from .search_bar import ViewerSearchBar

_DOC_CSS = """
<style>
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 14px;
    line-height: 1.6;
    color: #24292e;
    padding: 24px 32px;
    max-width: 860px;
    margin: 0 auto;
}
h1, h2, h3, h4, h5, h6 {
    color: #1a1a1a;
    margin-top: 1.4em;
    margin-bottom: 0.6em;
    font-weight: 600;
}
h1 { font-size: 1.8em; border-bottom: 1px solid #eaecef; padding-bottom: 0.3em; }
h2 { font-size: 1.4em; border-bottom: 1px solid #eaecef; padding-bottom: 0.2em; }
h3 { font-size: 1.2em; }
h4 { font-size: 1.05em; }
p {
    margin-top: 0.5em;
    margin-bottom: 0.8em;
}
ul, ol {
    margin-top: 0.4em;
    margin-bottom: 0.8em;
    padding-left: 28px;
}
li {
    margin-bottom: 0.3em;
}
table {
    border-collapse: collapse;
    width: 100%;
    margin-top: 1em;
    margin-bottom: 1.2em;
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
    margin: 1em 0;
    background-color: #f6f8fa;
}
code {
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
    font-size: 0.9em;
    background-color: #f6f8fa;
    padding: 2px 5px;
    border-radius: 4px;
}
pre {
    background-color: #f6f8fa;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 12px 16px;
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
    font-size: 13px;
    line-height: 1.45;
}
hr {
    border: 0;
    height: 1px;
    background-color: #d0d7de;
    margin: 1.5em 0;
}
img {
    max-width: 100%;
}
</style>
"""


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


class DocumentPanel(BaseViewerPanel):
    """Rich document viewing panel for Word (.docx, .doc), RTF, and ODT."""

    SUPPORTED_EXTENSIONS = frozenset({".docx", ".doc", ".rtf", ".odt"})
    REQUIRED_PACKAGES = ["python-docx"]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error / Warning banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("ErrorBanner")
        self.error_banner.setStyleSheet(
            "QFrame#ErrorBanner { background-color: #fff3cd; border-bottom: 1px solid #ffeeba; padding: 4px; }"
        )
        banner_layout = QHBoxLayout(self.error_banner)
        banner_layout.setContentsMargins(8, 4, 8, 4)
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #856404; font-weight: 500;")
        banner_layout.addWidget(self.error_label)
        banner_layout.addStretch()
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Main rich text browser
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        layout.addWidget(self.browser)

        # 3. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self.search_bar.search_text_changed.connect(lambda t: self._find_text(t, forward=True))
        self.search_bar.find_next_requested.connect(lambda: self._find_text(self.search_bar.search_input.text(), forward=True))
        self.search_bar.find_prev_requested.connect(lambda: self._find_text(self.search_bar.search_input.text(), forward=False))
        self.search_bar.closed.connect(self._on_search_closed)
        layout.addWidget(self.search_bar)

        # Zoom shortcuts
        self._zoom_in = QShortcut(QKeySequence.StandardKey.ZoomIn, self)
        self._zoom_in.activated.connect(self.browser.zoomIn)
        self._zoom_out = QShortcut(QKeySequence.StandardKey.ZoomOut, self)
        self._zoom_out.activated.connect(self.browser.zoomOut)

    def show_search_bar(self) -> None:
        """Display search bar for finding text in document."""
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

    def load(self, filepath: str) -> None:
        """Load and display document content."""
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.browser.clear()

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("Document is empty."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        if ext == ".docx":
            self._load_docx(filepath)
        elif ext in {".doc", ".rtf", ".odt"}:
            self._load_legacy_doc(filepath, ext)
        else:
            self._load_docx(filepath)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _load_docx(self, filepath: str) -> None:
        try:
            import docx
            from docx.opc.exceptions import PackageNotFoundError

            doc = docx.Document(filepath)
            body_parts = []

            for elem in doc.element.body:
                tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
                if tag == "p":
                    p = docx.text.paragraph.Paragraph(elem, doc)
                    text = p.text.strip()
                    if not text:
                        continue

                    style_name = p.style.name.lower() if p.style and p.style.name else ""
                    # Handle heading levels
                    if "heading 1" in style_name:
                        body_parts.append(f"<h2>{html.escape(text)}</h2>")
                    elif "heading 2" in style_name:
                        body_parts.append(f"<h3>{html.escape(text)}</h3>")
                    elif "heading 3" in style_name:
                        body_parts.append(f"<h4>{html.escape(text)}</h4>")
                    elif "title" in style_name:
                        body_parts.append(f"<h1>{html.escape(text)}</h1>")
                    else:
                        # Construct paragraph with run formatting (bold, italic, monospace)
                        p_html = []
                        for run in p.runs:
                            run_text = html.escape(run.text)
                            if run.bold:
                                run_text = f"<b>{run_text}</b>"
                            if run.italic:
                                run_text = f"<i>{run_text}</i>"
                            if run.underline:
                                run_text = f"<u>{run_text}</u>"
                            if run.font.name and any(
                                mono in run.font.name.lower()
                                for mono in ("consolas", "courier", "mono", "menlo", "monaco")
                            ):
                                run_text = f"<code>{run_text}</code>"
                            p_html.append(run_text)
                        joined = "".join(p_html) if p_html else html.escape(text)

                        if "quote" in style_name:
                            body_parts.append(f"<blockquote><p>{joined}</p></blockquote>")
                        elif "code" in style_name or "macro" in style_name:
                            body_parts.append(f"<pre><code>{joined}</code></pre>")
                        else:
                            body_parts.append(f"<p>{joined}</p>")

                elif tag == "tbl":
                    tbl = docx.table.Table(elem, doc)
                    t_html = ["<table>"]
                    for r_idx, row in enumerate(tbl.rows):
                        t_html.append("<tr>")
                        cell_tag = "th" if r_idx == 0 else "td"
                        for cell in row.cells:
                            c_text = html.escape(cell.text.strip())
                            t_html.append(f"<{cell_tag}>{c_text}</{cell_tag}>")
                        t_html.append("</tr>")
                    t_html.append("</table>")
                    body_parts.append("".join(t_html))

            full_html = f"<html><head>{_DOC_CSS}</head><body>{''.join(body_parts)}</body></html>"
            self.browser.setHtml(full_html)

        except (zipfile.BadZipFile, Exception) as e:
            self._show_error(tr("Could not read DOCX document: %s") % str(e))
            self.browser.setPlainText(tr("Unable to display document."))

    def _load_legacy_doc(self, filepath: str, ext: str) -> None:
        # On macOS, textutil is a built-in tool that natively converts doc, rtf, odt to HTML
        if sys.platform == "darwin":
            try:
                cmd = ["/usr/bin/textutil", "-convert", "html", "-stdout", filepath]
                res = subprocess.run(cmd, capture_output=True, text=True, check=False)
                if res.returncode == 0 and res.stdout.strip():
                    self.browser.setHtml(res.stdout)
                    return
            except Exception:
                pass

        # Fallback text extraction
        try:
            with open(filepath, "rb") as f:
                raw = f.read(1024 * 1024)
            extracted = _extract_printable_text(raw)
            self._show_error(
                tr("Showing extracted text preview for legacy format (%s).") % ext
            )
            full_html = f"<html><head>{_DOC_CSS}</head><body><p>{extracted}</p></body></html>"
            self.browser.setHtml(full_html)
        except Exception as e:
            self._show_error(tr("Error loading file: %s") % str(e))
            self.browser.setPlainText("")

    def cleanup(self) -> None:
        self.browser.clear()

    def retranslate_ui(self) -> None:
        pass
