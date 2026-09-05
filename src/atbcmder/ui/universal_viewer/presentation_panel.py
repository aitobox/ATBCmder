"""PresentationPanel — Slide card reader for PPTX and PPT files."""
from __future__ import annotations

import base64
import html
import os
import re
import zipfile
from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt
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

_PPT_CSS = """
<style>
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background-color: #f4f5f7;
    color: #24292e;
    padding: 24px;
    margin: 0;
}
.slide-card {
    background: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    padding: 24px 32px;
    margin-bottom: 24px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.08);
    max-width: 820px;
    margin-left: auto;
    margin-right: auto;
}
.slide-header {
    border-bottom: 2px solid #0969da;
    padding-bottom: 8px;
    margin-bottom: 16px;
}
.slide-badge {
    display: inline-block;
    background-color: #0969da;
    color: #ffffff;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 12px;
    margin-bottom: 6px;
}
.slide-title {
    font-size: 1.5em;
    font-weight: 700;
    color: #1f2328;
    margin: 4px 0 0 0;
}
.slide-body {
    font-size: 14px;
    line-height: 1.6;
    color: #333333;
}
.slide-body ul {
    padding-left: 24px;
    margin: 8px 0;
}
.slide-body li {
    margin-bottom: 6px;
}
.slide-notes {
    margin-top: 18px;
    padding: 10px 14px;
    background-color: #f6f8fa;
    border-left: 4px solid #8c959f;
    border-radius: 0 4px 4px 0;
    font-size: 12px;
    color: #57606a;
}
.notes-title {
    font-weight: 600;
    margin-bottom: 4px;
    color: #24292e;
}
table {
    border-collapse: collapse;
    width: 100%;
    margin: 12px 0;
}
th, td {
    border: 1px solid #d0d7de;
    padding: 6px 10px;
    text-align: left;
    font-size: 13px;
}
th {
    background-color: #f6f8fa;
    font-weight: 600;
}
img {
    max-width: 100%;
    height: auto;
    border-radius: 4px;
    margin: 8px auto;
}
</style>
"""


def _extract_printable_text(raw_bytes: bytes) -> str:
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


class PresentationPanel(BaseViewerPanel):
    """Viewer panel rendering PPTX and PPT presentations as a stream of slide cards."""

    SUPPORTED_EXTENSIONS = frozenset({".pptx", ".ppt"})
    REQUIRED_PACKAGES = ["python-pptx"]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Error / Notification banner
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

        # Central browser
        self.browser = QTextBrowser(self)
        layout.addWidget(self.browser)

        # Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self.search_bar.search_text_changed.connect(lambda t: self._find_text(t, forward=True))
        self.search_bar.find_next_requested.connect(lambda: self._find_text(self.search_bar.search_input.text(), forward=True))
        self.search_bar.find_prev_requested.connect(lambda: self._find_text(self.search_bar.search_input.text(), forward=False))
        self.search_bar.closed.connect(self._on_search_closed)
        layout.addWidget(self.search_bar)

        self._current_slide_idx: int = 1
        self._total_slides: int = 0
        self.browser.installEventFilter(self)

        # Zoom shortcuts
        self._zoom_in = QShortcut(QKeySequence.StandardKey.ZoomIn, self)
        self._zoom_in.activated.connect(self.browser.zoomIn)
        self._zoom_out = QShortcut(QKeySequence.StandardKey.ZoomOut, self)
        self._zoom_out.activated.connect(self.browser.zoomOut)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched == self.browser and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_PageDown:
                if self._total_slides > 1:
                    self.go_next_slide()
                    return True
            elif event.key() == Qt.Key.Key_PageUp:
                if self._total_slides > 1:
                    self.go_prev_slide()
                    return True
        return super().eventFilter(watched, event)

    def go_next_slide(self) -> None:
        """Navigate smoothly to the next slide."""
        if self._total_slides > 0 and self._current_slide_idx < self._total_slides:
            self._current_slide_idx += 1
            self.browser.scrollToAnchor(f"slide_{self._current_slide_idx}")

    def go_prev_slide(self) -> None:
        """Navigate smoothly to the previous slide."""
        if self._total_slides > 0 and self._current_slide_idx > 1:
            self._current_slide_idx -= 1
            self.browser.scrollToAnchor(f"slide_{self._current_slide_idx}")

    def show_search_bar(self) -> None:
        """Display search bar for finding text in slides."""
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
        """Load and display presentation content."""
        self.filepath = filepath
        self._is_loaded = True
        self._current_slide_idx = 1
        self._total_slides = 0
        self.error_banner.hide()
        self.browser.clear()

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("Presentation is empty."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        if ext == ".pptx":
            self._load_pptx(filepath)
        elif ext == ".ppt":
            self._load_ppt(filepath)
        else:
            self._load_pptx(filepath)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _load_pptx(self, filepath: str) -> None:
        try:
            from pptx import Presentation

            prs = Presentation(filepath)
            slides = list(prs.slides)
            total = len(slides)

            if total == 0:
                self._show_error(tr("Presentation contains no slides."))
                return

            self._total_slides = total
            self._current_slide_idx = 1

            cards_html = []
            for idx, slide in enumerate(slides, start=1):
                title_text = ""
                body_parts = []
                notes_text = ""

                # Extract title
                if slide.shapes.title and slide.shapes.title.has_text_frame:
                    title_text = slide.shapes.title.text.strip()

                for shape in slide.shapes:
                    if shape == slide.shapes.title:
                        continue

                    # Table shape
                    if shape.has_table:
                        tbl = shape.table
                        t_html = ["<table>"]
                        for r_idx, row in enumerate(tbl.rows):
                            t_html.append("<tr>")
                            tag = "th" if r_idx == 0 else "td"
                            for cell in row.cells:
                                c_text = html.escape(cell.text.strip())
                                t_html.append(f"<{tag}>{c_text}</{tag}>")
                            t_html.append("</tr>")
                        t_html.append("</table>")
                        body_parts.append("".join(t_html))

                    # Picture shape
                    elif hasattr(shape, "image"):
                        try:
                            img_blob = shape.image.blob
                            if img_blob and len(img_blob) <= 20 * 1024 * 1024:
                                ct = getattr(shape.image, "content_type", "image/png")
                                b64 = base64.b64encode(img_blob).decode("ascii")
                                body_parts.append(f'<p align="center"><img src="data:{ct};base64,{b64}"/></p>')
                        except Exception:
                            pass

                    # Text shape
                    elif shape.has_text_frame:
                        for p in shape.text_frame.paragraphs:
                            p_text = p.text.strip()
                            if not p_text:
                                continue
                            if not title_text and not body_parts:
                                title_text = p_text
                            else:
                                body_parts.append(f"<p>• {html.escape(p_text)}</p>")

                # Extract notes
                try:
                    if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                        notes_text = slide.notes_slide.notes_text_frame.text.strip()
                except Exception:
                    pass

                # Build slide card HTML
                card = ['<div class="slide-card">']
                card.append(f'<a name="slide_{idx}"></a>')
                card.append('<div class="slide-header">')
                card.append(f'<div class="slide-badge">{tr("Slide %d / %d") % (idx, total)}</div>')
                card_title = html.escape(title_text) if title_text else tr("Untitled Slide")
                card.append(f'<div class="slide-title">{card_title}</div>')
                card.append("</div>")

                card.append('<div class="slide-body">')
                if body_parts:
                    card.append("".join(body_parts))
                elif not title_text:
                    card.append(f"<p><i>{tr('(No text content)')}</i></p>")
                card.append("</div>")

                if notes_text:
                    card.append('<div class="slide-notes">')
                    card.append(f'<div class="notes-title">{tr("Presenter Notes:")}</div>')
                    card.append(f"<p>{html.escape(notes_text)}</p>")
                    card.append("</div>")

                card.append("</div>")
                cards_html.append("".join(card))

            full_html = f"<html><head>{_PPT_CSS}</head><body>{''.join(cards_html)}</body></html>"
            self.browser.setHtml(full_html)

        except (zipfile.BadZipFile, Exception) as e:
            self._show_error(tr("Could not read PPTX presentation: %s") % str(e))
            self.browser.setPlainText(tr("Unable to display presentation."))

    def _load_ppt(self, filepath: str) -> None:
        try:
            with open(filepath, "rb") as f:
                raw = f.read(1024 * 1024)
            extracted = _extract_printable_text(raw)
            self._show_error(
                tr("Showing extracted text preview for legacy format (.ppt).")
            )
            card = (
                f'<div class="slide-card"><div class="slide-header">'
                f'<div class="slide-title">{tr("Extracted Presentation Text")}</div></div>'
                f'<div class="slide-body"><p>{extracted}</p></div></div>'
            )
            full_html = f"<html><head>{_PPT_CSS}</head><body>{card}</body></html>"
            self.browser.setHtml(full_html)
        except Exception as e:
            self._show_error(tr("Error loading presentation: %s") % str(e))
            self.browser.setPlainText("")

    def cleanup(self) -> None:
        self._current_slide_idx = 1
        self._total_slides = 0
        self.browser.clear()

    def retranslate_ui(self) -> None:
        pass
