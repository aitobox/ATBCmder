"""EmailPanel — Native email archive (.eml) viewer with headers, rich body, and attachments."""
from __future__ import annotations

import email
from email.header import decode_header, make_header
import html
import logging
import os
import re
from typing import Optional

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QFont, QImage, QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from .base_panel import BaseViewerPanel
from .search_bar import ViewerSearchBar

_log = logging.getLogger(__name__)


def _decode_header_str(raw_header: Optional[str]) -> str:
    """Decode MIME RFC 2047 encoded header string safely."""
    if not raw_header:
        return ""
    try:
        return str(make_header(decode_header(raw_header)))
    except Exception:
        return str(raw_header)


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    for unit in ["KB", "MB", "GB"]:
        size_bytes /= 1024.0
        if size_bytes < 1024.0 or unit == "GB":
            return f"{size_bytes:.1f} {unit}"
    return f"{size_bytes:.1f} TB"


_EMAIL_CSS = """
<style>
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 14px;
    line-height: 1.6;
    color: #24292e;
    background-color: #ffffff;
    padding: 20px 24px;
    margin: 0;
}
p { margin-top: 0; margin-bottom: 12px; }
table { border-collapse: collapse; margin: 12px 0; }
th, td { border: 1px solid #d0d7de; padding: 6px 10px; }
blockquote {
    border-left: 3px solid #0969da;
    color: #57606a;
    padding-left: 12px;
    margin: 12px 0;
}
pre {
    background-color: #f6f8fa;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    padding: 12px;
    font-family: monospace;
}
a { color: #0969da; text-decoration: none; }
</style>
"""


class EmailPanel(BaseViewerPanel):
    """Panel providing email inspection for .eml files with decoded headers, body, and attachments."""

    SUPPORTED_EXTENSIONS = frozenset({".eml"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("EmailPanel")

        self._attachments: list[tuple[str, int, bytes]] = []  # (filename, size, data)

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("EmailErrorBanner")
        self.error_banner.setStyleSheet("background-color: #ffebe9; border-bottom: 1px solid #ff8182;")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(12, 6, 12, 6)
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #cf222e; font-weight: 500;")
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Header Card
        header_card = QFrame(self)
        header_card.setStyleSheet("background-color: #f6f8fa; border-bottom: 1px solid #d0d7de; padding: 4px;")
        hc_layout = QVBoxLayout(header_card)
        hc_layout.setContentsMargins(16, 12, 16, 12)
        hc_layout.setSpacing(6)

        # Subject
        self.subject_label = QLabel(tr("No Subject"), header_card)
        subj_font = QFont()
        subj_font.setPointSize(16)
        subj_font.setBold(True)
        self.subject_label.setFont(subj_font)
        self.subject_label.setStyleSheet("color: #1f2328;")
        self.subject_label.setWordWrap(True)
        hc_layout.addWidget(self.subject_label)

        # Meta rows (From, To, Date)
        meta_layout = QVBoxLayout()
        meta_layout.setSpacing(3)

        self.from_label = QLabel("", header_card)
        self.from_label.setStyleSheet("font-size: 12px; color: #24292e;")
        meta_layout.addWidget(self.from_label)

        self.to_label = QLabel("", header_card)
        self.to_label.setStyleSheet("font-size: 12px; color: #57606a;")
        meta_layout.addWidget(self.to_label)

        self.date_label = QLabel("", header_card)
        self.date_label.setStyleSheet("font-size: 11px; color: #8c959f;")
        meta_layout.addWidget(self.date_label)

        hc_layout.addLayout(meta_layout)
        layout.addWidget(header_card)

        # 3. Attachments Bar (hidden if no attachments)
        self.attach_frame = QFrame(self)
        self.attach_frame.setStyleSheet("background-color: #f0f4f9; border-bottom: 1px solid #d0d7de; padding: 4px;")
        af_layout = QHBoxLayout(self.attach_frame)
        af_layout.setContentsMargins(16, 6, 16, 6)
        af_layout.setSpacing(8)

        self.af_title = QLabel(tr("📎 Attachments:"), self.attach_frame)
        self.af_title.setStyleSheet("font-size: 12px; font-weight: 600; color: #0969da;")
        af_layout.addWidget(self.af_title)

        self.attach_list = QListWidget(self.attach_frame)
        self.attach_list.setFlow(QListWidget.Flow.LeftToRight)
        self.attach_list.setFixedHeight(32)
        self.attach_list.setStyleSheet(
            "QListWidget { background: transparent; border: none; } "
            "QListWidget::item { background: #ffffff; border: 1px solid #d0d7de; "
            "border-radius: 4px; padding: 2px 8px; margin-right: 6px; } "
            "QListWidget::item:hover { background: #eef2ff; border-color: #0969da; }"
        )
        af_layout.addWidget(self.attach_list, 1)

        self.btn_save_attach = QPushButton(tr("Save Attachment..."), self.attach_frame)
        af_layout.addWidget(self.btn_save_attach)

        self.attach_frame.hide()
        layout.addWidget(self.attach_frame)

        # 4. Email Body Browser
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet("QTextBrowser { border: none; background-color: #ffffff; }")
        layout.addWidget(self.browser, 1)

        # 5. Search Bar
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        layout.addWidget(self.search_bar)

    def _connect_signals(self) -> None:
        self.btn_save_attach.clicked.connect(self._save_selected_attachment)
        self.attach_list.itemDoubleClicked.connect(lambda _: self._save_selected_attachment())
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
        self.attach_frame.hide()
        self.attach_list.clear()
        self._attachments.clear()
        self.browser.clear()

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("Email file is empty or missing."))
            return

        try:
            with open(filepath, "rb") as f:
                msg = email.message_from_binary_file(f)

            subject = _decode_header_str(msg.get("subject")) or tr("(No Subject)")
            from_hdr = _decode_header_str(msg.get("from")) or tr("Unknown Sender")
            to_hdr = _decode_header_str(msg.get("to")) or ""
            date_hdr = _decode_header_str(msg.get("date")) or ""

            self.subject_label.setText(subject)
            self.from_label.setText(f"<b>{tr('From:')}</b> {html.escape(from_hdr)}")
            self.to_label.setText(f"<b>{tr('To:')}</b> {html.escape(to_hdr)}" if to_hdr else "")
            self.date_label.setText(date_hdr)

            # Extract body and attachments
            html_body: Optional[str] = None
            text_body: Optional[str] = None

            for part in msg.walk():
                content_disposition = str(part.get("Content-Disposition", ""))
                filename = part.get_filename()
                if filename:
                    filename = _decode_header_str(filename)
                content_type = part.get_content_type()

                cid = part.get("Content-ID")
                clean_cid = str(cid).strip("<> \r\n") if cid else ""

                if "attachment" in content_disposition.lower() or (filename and "inline" not in content_disposition.lower() and not clean_cid):
                    payload = part.get_payload(decode=True) or b""
                    self._attachments.append((filename or "attachment.bin", len(payload), payload))
                elif content_type.startswith("image/") and clean_cid:
                    # Inline CID image embedded in HTML body
                    payload = part.get_payload(decode=True) or b""
                    if payload:
                        img = QImage.fromData(payload)
                        if not img.isNull():
                            self.browser.document().addResource(
                                QTextDocument.ResourceType.ImageResource,
                                QUrl(f"cid:{clean_cid}"),
                                img,
                            )
                elif content_type == "text/html" and html_body is None:
                    payload_bytes = part.get_payload(decode=True) or b""
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        html_body = payload_bytes.decode(charset, errors="replace")
                    except Exception:
                        html_body = payload_bytes.decode("utf-8", errors="replace")
                elif content_type == "text/plain" and text_body is None:
                    payload_bytes = part.get_payload(decode=True) or b""
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        text_body = payload_bytes.decode(charset, errors="replace")
                    except Exception:
                        text_body = payload_bytes.decode("utf-8", errors="replace")

            # Set Body
            if html_body:
                full_html = f"<html><head>{_EMAIL_CSS}</head><body>{html_body}</body></html>"
                self.browser.setHtml(full_html)
            elif text_body:
                escaped_text = html.escape(text_body).replace("\n", "<br/>")
                full_html = f"<html><head>{_EMAIL_CSS}</head><body><p>{escaped_text}</p></body></html>"
                self.browser.setHtml(full_html)
            else:
                self.browser.setHtml(f"<html><head>{_EMAIL_CSS}</head><body><i>{tr('(No content)')}</i></body></html>")

            # Populate attachments
            if self._attachments:
                for fn, size, _ in self._attachments:
                    item_text = f"{fn} ({_format_size(size)})"
                    self.attach_list.addItem(QListWidgetItem(item_text))
                self.attach_frame.show()

        except Exception as e:
            _log.warning("Failed to parse email %s: %s", filepath, e)
            self._show_error(tr("Could not read email file: %s") % str(e))

    def _save_selected_attachment(self) -> None:
        idx = self.attach_list.currentRow()
        if idx < 0 and self._attachments:
            idx = 0
        if 0 <= idx < len(self._attachments):
            fn, _, data = self._attachments[idx]
            dest, _ = QFileDialog.getSaveFileName(self, tr("Save Attachment"), fn)
            if dest:
                try:
                    with open(dest, "wb") as out:
                        out.write(data)
                    QMessageBox.information(self, tr("Saved"), tr("Attachment saved successfully."))
                except Exception as e:
                    QMessageBox.warning(self, tr("Error"), tr("Failed to save attachment: %s") % str(e))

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
        self.subject_label.setText(tr("No Subject"))
        self.from_label.setText("")
        self.to_label.setText("")
        self.date_label.setText("")
        self.attach_list.clear()
        self._attachments.clear()
        self.attach_frame.hide()

    def retranslate_ui(self) -> None:
        self.af_title.setText(tr("📎 Attachments:"))
        self.btn_save_attach.setText(tr("Save Attachment..."))
