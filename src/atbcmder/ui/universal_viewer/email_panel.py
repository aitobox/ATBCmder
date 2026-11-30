"""EmailPanel — Native email archive (.eml) viewer with headers, rich body, and attachments."""
from __future__ import annotations

import email
from email.header import decode_header, make_header
import html
import logging
import os
import re
import stat
from typing import Optional

from PySide6.QtCore import QEvent, QUrl, Qt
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

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.utils import _is_dark_mode
from .base_panel import BaseViewerPanel
from .search_bar import ViewerSearchBar
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill

_log = logging.getLogger(__name__)


def _decode_header_str(raw_header: Optional[str]) -> str:
    """Decode MIME RFC 2047 encoded header string safely."""
    if not raw_header:
        return ""
    try:
        return str(make_header(decode_header(raw_header)))
    except Exception:  # Malformed header: show it raw.
        return str(raw_header)


def _sanitize_attachment_filename(raw_name: Optional[str]) -> str:
    """Strip directory components and control characters from attachment filenames."""
    name = str(raw_name or "").replace("\\", "/")
    name = os.path.basename(name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if name in ("", ".", ".."):
        return "attachment.bin"
    return name


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    for unit in ["KB", "MB", "GB"]:
        size_bytes /= 1024.0
        if size_bytes < 1024.0 or unit == "GB":
            return f"{size_bytes:.1f} {unit}"
    return f"{size_bytes:.1f} TB"


def _panel_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


def _build_email_css(dark: bool) -> str:
    """Build light- or dark-mode HTML stylesheet for the email body."""
    if dark:
        text = "#e6edf3"
        bg = "#1e1e20"
        border = "#3a3a3c"
        quote_border = "#62a8ff"
        quote_text = "#98989d"
        pre_bg = "#252529"
        link = "#58a6ff"
    else:
        text = "#24292e"
        bg = "#ffffff"
        border = "#d0d7de"
        quote_border = "#0969da"
        quote_text = "#57606a"
        pre_bg = "#f6f8fa"
        link = "#0969da"

    return f"""
<style>
body {{
    font-size: {font_px('callout')}px;
    line-height: 1.6;
    color: {text};
    background-color: {bg};
    padding: 20px 24px;
    margin: 0;
}}
p {{ margin-top: 0; margin-bottom: 12px; }}
table {{ border-collapse: collapse; margin: 12px 0; }}
th, td {{ border: 1px solid {border}; padding: 6px 10px; }}
blockquote {{
    border-left: 3px solid {quote_border};
    color: {quote_text};
    padding-left: 12px;
    margin: 12px 0;
}}
pre {{
    background-color: {pre_bg};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 12px;
    font-family: "Menlo", "Monaco", "Consolas", "Courier";
}}
a {{ color: {link}; text-decoration: none; }}
</style>
"""


_EMAIL_CSS = _build_email_css(False)


class EmailPanel(BaseViewerPanel):
    """Panel providing email inspection for .eml files with decoded headers, body, and attachments."""

    SUPPORTED_EXTENSIONS = frozenset({".eml"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("EmailPanel")

        self.filepath: str = ""
        self._attachments: list[tuple[str, int, bytes]] = []  # (filename, size, data)
        self._inline_images: list[tuple[str, QImage]] = []
        self._body_fragment: Optional[str] = None
        self._raw_subject: Optional[str] = None
        self._raw_from: Optional[str] = None
        self._raw_to: Optional[str] = None
        self._raw_date: str = ""
        self._error_state: Optional[tuple[str, str]] = None

        self._setup_ui()
        self._connect_signals()
        self._apply_theme()
        try:
            from atbcmder.core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            _log.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("EmailErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Header Card
        self.header_card = QFrame(self)
        self.header_card.setObjectName("EmailHeaderCard")
        hc_layout = QVBoxLayout(self.header_card)
        hc_layout.setContentsMargins(*insets("xl", "lg"))
        hc_layout.setSpacing(space("sm"))

        # Subject
        self.subject_label = QLabel(tr("No Subject"), self.header_card)
        subj_font = QFont()
        subj_font.setPointSize(16)
        subj_font.setBold(True)
        self.subject_label.setFont(subj_font)
        self.subject_label.setWordWrap(True)
        hc_layout.addWidget(self.subject_label)

        # Meta rows (From, To, Date)
        meta_layout = QVBoxLayout()
        meta_layout.setSpacing(space("xxs"))

        self.from_label = QLabel("", self.header_card)
        meta_layout.addWidget(self.from_label)

        self.to_label = QLabel("", self.header_card)
        meta_layout.addWidget(self.to_label)

        self.date_label = QLabel("", self.header_card)
        meta_layout.addWidget(self.date_label)

        hc_layout.addLayout(meta_layout)
        layout.addWidget(self.header_card)

        # 3. Attachments Bar (hidden if no attachments)
        self.attach_frame = QFrame(self)
        self.attach_frame.setObjectName("EmailAttachFrame")
        af_layout = QHBoxLayout(self.attach_frame)
        af_layout.setContentsMargins(*insets("xl", "sm"))
        af_layout.setSpacing(space("md"))

        self.af_title = QLabel(tr("📎 Attachments:"), self.attach_frame)
        af_layout.addWidget(self.af_title)

        self.attach_list = QListWidget(self.attach_frame)
        self.attach_list.setFlow(QListWidget.Flow.LeftToRight)
        self.attach_list.setFixedHeight(32)
        af_layout.addWidget(self.attach_list, 1)

        self.btn_save_attach = QPushButton(tr("Save Attachment..."), self.attach_frame)
        af_layout.addWidget(self.btn_save_attach)

        self.attach_frame.hide()
        layout.addWidget(self.attach_frame)

        # 4. Email Body Browser
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        layout.addWidget(self.browser, 1)

        # 5. Search Bar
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
            dark = _panel_is_dark()
            if dark:
                styles = [
                    (self.error_banner, "background-color: #3d1b1e; border-bottom: 1px solid #a33b41;"),
                    (self.error_label, "color: #ff8a80; font-weight: 500; background: transparent;"),
                    (
                        self.header_card,
                        "QFrame#EmailHeaderCard { background-color: #252528; color: #f5f5f7; "
                        "border-bottom: 1px solid #3a3a3c; padding: 4px; }",
                    ),
                    (self.subject_label, "color: #f5f5f7; background: transparent;"),
                    (self.from_label, f"font-size: {font_px('footnote')}px; color: #e5e5ea; background: transparent;"),
                    (self.to_label, f"font-size: {font_px('footnote')}px; color: #a7a7ad; background: transparent;"),
                    (self.date_label, f"font-size: {font_px('caption')}px; color: #8e8e93; background: transparent;"),
                    (
                        self.attach_frame,
                        "QFrame#EmailAttachFrame { background-color: #222226; color: #f5f5f7; "
                        "border-bottom: 1px solid #3a3a3c; padding: 4px; }",
                    ),
                    (self.af_title, f"font-size: {font_px('footnote')}px; font-weight: 600; color: #62a8ff; background: transparent;"),
                    (
                        self.attach_list,
                        "QListWidget { background: transparent; border: none; color: #f5f5f7; } "
                        "QListWidget::item { background: #2c2c2e; color: #f5f5f7; border: 1px solid #48484e; "
                        "border-radius: 4px; padding: 2px 8px; margin-right: 6px; } "
                        "QListWidget::item:hover { background: #36363a; color: #ffffff; border-color: #62a8ff; } "
                        f"QListWidget::item:selected {{ background: {accent_fill()}; color: #ffffff; border-color: {accent_fill()}; }}",
                    ),
                    (self.browser, "QTextBrowser { border: none; background-color: #1e1e20; color: #e6edf3; }"),
                ]
            else:
                styles = [
                    (self.error_banner, "background-color: #ffebe9; border-bottom: 1px solid #ff8182;"),
                    (self.error_label, "color: #cf222e; font-weight: 500; background: transparent;"),
                    (
                        self.header_card,
                        "QFrame#EmailHeaderCard { background-color: #f6f8fa; color: #1f2328; "
                        "border-bottom: 1px solid #d0d7de; padding: 4px; }",
                    ),
                    (self.subject_label, "color: #1f2328; background: transparent;"),
                    (self.from_label, f"font-size: {font_px('footnote')}px; color: #24292e; background: transparent;"),
                    (self.to_label, f"font-size: {font_px('footnote')}px; color: #57606a; background: transparent;"),
                    (self.date_label, f"font-size: {font_px('caption')}px; color: #8c959f; background: transparent;"),
                    (
                        self.attach_frame,
                        "QFrame#EmailAttachFrame { background-color: #f0f4f9; color: #1f2328; "
                        "border-bottom: 1px solid #d0d7de; padding: 4px; }",
                    ),
                    (self.af_title, f"font-size: {font_px('footnote')}px; font-weight: 600; color: #0969da; background: transparent;"),
                    (
                        self.attach_list,
                        "QListWidget { background: transparent; border: none; color: #1f2328; } "
                        "QListWidget::item { background: #ffffff; color: #1f2328; border: 1px solid #d0d7de; "
                        "border-radius: 4px; padding: 2px 8px; margin-right: 6px; } "
                        "QListWidget::item:hover { background: #eef2ff; color: #1f2328; border-color: #0969da; } "
                        "QListWidget::item:selected { background: #0969da; color: #ffffff; border-color: #0969da; }",
                    ),
                    (self.browser, "QTextBrowser { border: none; background-color: #ffffff; color: #24292e; }"),
                ]

            for widget, style in styles:
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)

            prev_dark = getattr(self, "_rendered_dark", None)
            if (
                prev_dark != dark
                and self._is_loaded
                and (self._body_fragment is not None or (self._error_state is None and self.filepath))
            ):
                self._render_body_html()
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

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

        find_sc = QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        find_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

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

    def _render_body_html(self) -> None:
        """Render stored body fragment with theme-adapted CSS and inline CID resources."""
        dark = _panel_is_dark()
        self._rendered_dark = dark
        css = _build_email_css(dark)
        for cid_url, img in self._inline_images:
            self.browser.document().addResource(
                QTextDocument.ResourceType.ImageResource,
                QUrl(cid_url),
                img,
            )
        if self._body_fragment is not None:
            full_html = f"<html><head>{css}</head><body>{self._body_fragment}</body></html>"
        else:
            full_html = f"<html><head>{css}</head><body><i>{tr('(No content)')}</i></body></html>"
        self.browser.setHtml(full_html)

    def _apply_header_labels(self) -> None:
        """Populate header labels using current language translations."""
        if self._raw_subject is None and self._raw_from is None:
            self.subject_label.setText(tr("No Subject"))
            self.from_label.setText("")
            self.to_label.setText("")
            self.date_label.setText("")
            return

        subject = self._raw_subject or tr("(No Subject)")
        from_hdr = self._raw_from or tr("Unknown Sender")
        to_hdr = self._raw_to or ""
        self.subject_label.setText(subject)
        self.from_label.setText(f"<b>{tr('From:')}</b> {html.escape(from_hdr)}")
        self.to_label.setText(f"<b>{tr('To:')}</b> {html.escape(to_hdr)}" if to_hdr else "")
        self.date_label.setText(self._raw_date)

    def load(self, filepath: str) -> None:
        self.filepath = filepath
        self._is_loaded = True
        self._error_state = None
        self._body_fragment = None
        self._inline_images.clear()
        self._raw_subject = None
        self._raw_from = None
        self._raw_to = None
        self._raw_date = ""
        self.error_banner.hide()
        self.attach_frame.hide()
        self.attach_list.clear()
        self._attachments.clear()
        self.browser.clear()
        self._apply_header_labels()

        try:
            st = os.stat(filepath)
        except OSError:
            self._error_state = ("empty", "")
            self._show_error(tr("Email file is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._error_state = ("special", filepath)
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._error_state = ("empty", "")
            self._show_error(tr("Email file is empty or missing."))
            return

        try:
            with open(filepath, "rb") as f:
                msg = email.message_from_binary_file(f)

            self._raw_subject = _decode_header_str(msg.get("subject"))
            self._raw_from = _decode_header_str(msg.get("from"))
            self._raw_to = _decode_header_str(msg.get("to"))
            self._raw_date = _decode_header_str(msg.get("date")) or ""
            self._apply_header_labels()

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
                    safe_fn = _sanitize_attachment_filename(filename)
                    self._attachments.append((safe_fn, len(payload), payload))
                elif content_type.startswith("image/") and clean_cid:
                    # Inline CID image embedded in HTML body
                    payload = part.get_payload(decode=True) or b""
                    if payload:
                        img = QImage.fromData(payload)
                        if not img.isNull():
                            cid_url = f"cid:{clean_cid}"
                            self._inline_images.append((cid_url, img))
                            self.browser.document().addResource(
                                QTextDocument.ResourceType.ImageResource,
                                QUrl(cid_url),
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
                self._body_fragment = html_body
            elif text_body:
                escaped_text = html.escape(text_body).replace("\n", "<br/>")
                self._body_fragment = f"<p>{escaped_text}</p>"
            else:
                self._body_fragment = None
            self._render_body_html()

            # Populate attachments
            if self._attachments:
                for fn, size, _ in self._attachments:
                    item_text = f"{fn} ({_format_size(size)})"
                    self.attach_list.addItem(QListWidgetItem(item_text))
                self.attach_frame.show()

        except Exception as e:
            _log.warning("Failed to parse email %s: %s", filepath, e)
            self._error_state = ("read_error", str(e))
            self._show_error(safe_tr("Could not read email file: %s", str(e)))

    def _save_selected_attachment(self) -> None:
        idx = self.attach_list.currentRow()
        if idx < 0 and self._attachments:
            idx = 0
        if 0 <= idx < len(self._attachments):
            fn, _, data = self._attachments[idx]
            safe_fn = _sanitize_attachment_filename(fn)
            dest, _ = QFileDialog.getSaveFileName(self, tr("Save Attachment"), safe_fn)
            if dest:
                try:
                    with open(dest, "wb") as out:
                        out.write(data)
                    QMessageBox.information(self, tr("Saved"), tr("Attachment saved successfully."))
                except Exception as e:
                    QMessageBox.warning(self, tr("Error"), safe_tr("Failed to save attachment: %s", str(e)))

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
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.browser.clear()
        self._body_fragment = None
        self._inline_images.clear()
        self._raw_subject = None
        self._raw_from = None
        self._raw_to = None
        self._raw_date = ""
        self._error_state = None
        self._apply_header_labels()
        self.attach_list.clear()
        self._attachments.clear()
        self.attach_frame.hide()

    def retranslate_ui(self) -> None:
        self.af_title.setText(tr("📎 Attachments:"))
        self.btn_save_attach.setText(tr("Save Attachment..."))
        self.search_bar.retranslate_ui()
        self._apply_header_labels()
        if self._error_state is not None:
            kind, detail = self._error_state
            if kind == "empty":
                self._show_error(tr("Email file is empty or missing."))
            elif kind == "special":
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", detail))
            elif kind == "read_error":
                self._show_error(safe_tr("Could not read email file: %s", detail))
        elif self._is_loaded and self._body_fragment is None and self.filepath:
            self._render_body_html()
