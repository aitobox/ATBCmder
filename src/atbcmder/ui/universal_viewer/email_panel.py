"""EmailPanel — Native email archive (.eml) viewer with headers, rich body, and attachments."""
from __future__ import annotations

import html
import logging
import os
import shutil
import stat
from typing import Iterator, Optional

from PySide6.QtCore import QEvent, QThreadPool, QUrl, Qt, Signal
from PySide6.QtGui import QFont, QImage, QKeySequence, QShortcut, QTextDocument
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import ptr, safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.utils import _is_dark_mode
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .code_viewer import CodeViewerWidget
from .document_search import DocumentSearch
from .email_auth import SenderChecks
from .email_helpers import (
    AttachmentInfo,
    EmailParseRunnable,
    EmailParseSignals,
    ParsedEmail,
    decode_header_str as _decode_header_str,
    extract_all_attachments,
    extract_attachment_bytes,
    extract_attachment_to_temp,
    format_size as _format_size,
    html_to_plain_fallback,
    parse_email_file,
    sanitize_attachment_filename as _sanitize_attachment_filename,
)
from .flow_layout import FlowLayout
from .html_zoom import HtmlZoomMixin, set_html_in_place
from .link_policy import LinkPolicy
from .mail_source import MessageSpan
from .search_bar import ViewerSearchBar
from .viewer_palette import viewer_palette
from ..in_window_feedback import notify_in_window

_log = logging.getLogger(__name__)

# Re-export helper aliases kept for backward compatibility with existing callers/tests.
__all__ = [
    "EmailPanel",
    "_build_email_css",
    "_decode_header_str",
    "_format_size",
    "_sanitize_attachment_filename",
]


def _panel_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


def _build_email_css(dark: bool, *, light_paper: bool = False) -> str:
    """Build light- or dark-mode HTML stylesheet for the email body."""
    use_dark = dark and not light_paper
    if use_dark:
        text = "#e6edf3"
        bg = "#1e1e20"
        border = "#3a3a3c"
        quote_border = "#62a8ff"
        quote_text = "#98989d"
        pre_bg = "#252529"
        link = "#58a6ff"
    else:
        text = "#1e1e1e" if light_paper else "#24292e"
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
    white-space: pre-wrap;
}}
a {{ color: {link}; text-decoration: none; }}
</style>
"""


_EMAIL_CSS = _build_email_css(False)


class EmailPanel(HtmlZoomMixin, BaseViewerPanel):
    """Panel providing email inspection for .eml files with decoded headers, body, and attachments."""

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.EMAIL]
    ASYNC_PARSE_THRESHOLD: int = 64 * 1024
    SUPPORTED_EXTENSIONS = frozenset({".eml", ".emlx", ".msg"})

    CAPABILITIES = (
        ViewerCapabilities.SEARCH
        | ViewerCapabilities.SEARCH_OPTIONS
        | ViewerCapabilities.ZOOM
        | ViewerCapabilities.EDIT_HANDOFF
    )

    #: Emitted with the extracted temp file path when an attachment preview opens.
    preview_opened = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("EmailPanel")

        self.filepath: str = ""
        self._sender_checks = SenderChecks()
        self.async_parse_threshold: int = self.ASYNC_PARSE_THRESHOLD
        self._load_generation: int = 0
        self._span: Optional[MessageSpan] = None
        self._active_runnable: Optional[EmailParseRunnable] = None
        self._pending_signals: dict[int, EmailParseSignals] = {}

        self._attachments: list[AttachmentInfo] = []
        self._selected_attachment_idx: int = -1
        self._attach_chips: list[QFrame] = []
        self._attach_chip_buttons: list[tuple[QPushButton, QPushButton, QPushButton]] = []
        self._preview_temp_dirs: list[str] = []
        self._preview_dialogs: list[QWidget] = []

        self._inline_images: list[tuple[str, QImage]] = []
        self._body_fragment: Optional[str] = None  # sanitized HTML body
        self._plain_body: Optional[str] = None
        self._raw_source: str = ""
        self._view_mode: str = "html"  # "html" | "plain" | "raw"
        self._light_paper: bool = False

        self._raw_subject: Optional[str] = None
        self._raw_from: Optional[str] = None
        self._raw_to: Optional[str] = None
        self._raw_cc: str = ""
        self._raw_reply_to: str = ""
        self._raw_date: str = ""
        self._error_state: Optional[tuple[str, str]] = None

        self._setup_ui()
        self._connect_signals()
        self._apply_theme()
        self.bind_theme(self._on_theme_changed)

    @property
    def is_loading(self) -> bool:
        return self._active_runnable is not None

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error / Warning Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("EmailErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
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
        self.subject_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        hc_layout.addWidget(self.subject_label)

        # Meta rows (From, To, Cc, Reply-To, Date) — all mouse-selectable
        meta_layout = QVBoxLayout()
        meta_layout.setSpacing(space("xxs"))

        self.from_label = QLabel("", self.header_card)
        self.to_label = QLabel("", self.header_card)
        self.cc_label = QLabel("", self.header_card)
        self.reply_to_label = QLabel("", self.header_card)
        self.date_label = QLabel("", self.header_card)

        for lbl in (
            self.from_label,
            self.to_label,
            self.cc_label,
            self.reply_to_label,
            self.date_label,
        ):
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lbl.setWordWrap(True)
            meta_layout.addWidget(lbl)

        self.cc_label.hide()
        self.reply_to_label.hide()

        hc_layout.addLayout(meta_layout)

        self._checks_row = QWidget(self.header_card)
        self._checks_layout = QHBoxLayout(self._checks_row)
        self._checks_layout.setContentsMargins(0, 0, 0, 0)
        self._checks_layout.setSpacing(space("xs"))
        self._checks_layout.addStretch(1)
        self._check_badges: list[QLabel] = []
        self._checks_row.hide()
        hc_layout.addWidget(self._checks_row)

        # View-mode switcher & Light Paper Background toggle
        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, space("xs"), 0, 0)
        controls_row.setSpacing(space("sm"))

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        self.btn_mode_html = QPushButton(tr("HTML"), self.header_card)
        self.btn_mode_html.setCheckable(True)
        self.btn_mode_html.setChecked(True)
        self.btn_mode_text = QPushButton(tr("Plain Text"), self.header_card)
        self.btn_mode_text.setCheckable(True)
        self.btn_mode_raw = QPushButton(tr("Raw Source"), self.header_card)
        self.btn_mode_raw.setCheckable(True)

        for btn in (self.btn_mode_html, self.btn_mode_text, self.btn_mode_raw):
            btn.setObjectName("EmailModeBtn")
            self._mode_group.addButton(btn)
            controls_row.addWidget(btn)

        controls_row.addStretch(1)

        self.btn_light_paper = QPushButton(tr("Light Paper"), self.header_card)
        self.btn_light_paper.setObjectName("EmailLightPaperBtn")
        self.btn_light_paper.setCheckable(True)
        self.btn_light_paper.setChecked(False)
        self.btn_light_paper.setToolTip(tr("Force a light paper background for HTML emails in dark mode"))
        controls_row.addWidget(self.btn_light_paper)

        self.btn_export_pdf = QPushButton(tr("Export to PDF"), self.header_card)
        self.btn_export_pdf.setEnabled(False)
        controls_row.addWidget(self.btn_export_pdf)

        hc_layout.addLayout(controls_row)
        layout.addWidget(self.header_card)

        # 3. Attachments Bar (wrapping chips + Preview + Save + Save All; hidden when empty)
        self.attach_frame = QFrame(self)
        self.attach_frame.setObjectName("EmailAttachFrame")
        af_outer = QVBoxLayout(self.attach_frame)
        af_outer.setContentsMargins(*insets("xl", "sm"))
        af_outer.setSpacing(space("sm"))

        af_top = QHBoxLayout()
        af_top.setSpacing(space("sm"))

        self.af_title = QLabel(tr("📎 Attachments:"), self.attach_frame)
        af_top.addWidget(self.af_title)
        af_top.addStretch(1)

        self.btn_preview_attach = QPushButton(tr("Preview"), self.attach_frame)
        self.btn_preview_attach.setObjectName("EmailAttachActionBtn")
        af_top.addWidget(self.btn_preview_attach)

        self.btn_save_attach = QPushButton(tr("Save Attachment..."), self.attach_frame)
        self.btn_save_attach.setObjectName("EmailAttachActionBtn")
        af_top.addWidget(self.btn_save_attach)

        self.btn_save_all_attach = QPushButton(tr("Save All..."), self.attach_frame)
        self.btn_save_all_attach.setObjectName("EmailAttachActionBtn")
        af_top.addWidget(self.btn_save_all_attach)

        af_outer.addLayout(af_top)

        # Wrapping attachment chips container using FlowLayout
        self.attach_chips_container = QWidget(self.attach_frame)
        self.attach_chips_container.setObjectName("EmailAttachChipsContainer")
        self.attach_flow_layout = FlowLayout(self.attach_chips_container, margin=0, h_spacing=6, v_spacing=6)
        af_outer.addWidget(self.attach_chips_container)

        # Synchronized hidden QListWidget kept for backward compatibility with existing consumers
        self.attach_list = QListWidget(self.attach_frame)
        self.attach_list.setFlow(QListWidget.Flow.LeftToRight)
        self.attach_list.hide()

        self.attach_frame.hide()
        layout.addWidget(self.attach_frame)

        # 4. Content Stack (Browser for HTML/Plain Text + CodeViewerWidget for Raw Source)
        self.content_stack = QStackedWidget(self)

        self.browser = QTextBrowser(self.content_stack)
        self._link_policy = LinkPolicy(self.browser, lambda: self.filepath)
        self.content_stack.addWidget(self.browser)

        self.raw_viewer = CodeViewerWidget(self.content_stack)
        self.raw_viewer.setReadOnly(True)
        self.content_stack.addWidget(self.raw_viewer)

        layout.addWidget(self.content_stack, 1)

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
            pal = viewer_palette()
            accent, on_accent = pal.accent, pal.on_accent
            browser_dark = dark and not (self._light_paper and self._view_mode == "html")
            # The message body is document content: it keeps the colours of the e-mail CSS.
            if browser_dark:
                browser_qss = "QTextBrowser { border: none; background-color: #1e1e20; color: #e6edf3; }"
            elif dark:
                browser_qss = "QTextBrowser { border: none; background-color: #ffffff; color: #1e1e1e; }"
            else:
                browser_qss = "QTextBrowser { border: none; background-color: #ffffff; color: #24292e; }"
            mode_btn_qss = (
                f"QPushButton {{ background: {pal.btn_bg}; color: {pal.body_fg}; border: 1px solid {pal.btn_border}; "
                f"border-radius: 5px; padding: 3px 10px; font-size: {font_px('caption')}px; }} "
                f"QPushButton:hover {{ background: {pal.btn_hover}; border-color: {accent}; }} "
                f"QPushButton:checked {{ background: {accent}; color: {on_accent}; border-color: {accent}; }}"
            )
            chip_base = (
                f"QFrame#EmailAttachChip {{ background: {pal.btn_bg}; color: {pal.body_fg}; "
                f"border: 1px solid {pal.btn_border}; border-radius: 6px; }}"
            )
            chip_selected = (
                f"QFrame#EmailAttachChip {{ background: {pal.selected_bg}; color: {pal.selected_fg}; "
                f"border: 1px solid {accent}; border-radius: 6px; }}"
            )
            chip_btn_qss = (
                f"QPushButton {{ background: transparent; color: {pal.body_fg}; border: none; "
                f"padding: 2px 5px; font-size: {font_px('caption')}px; }} "
                f"QPushButton:hover {{ color: {pal.link_fg}; }}"
            )
            label_qss = "font-size: {size}px; color: {color}; background: transparent;"
            styles = [
                (self.error_banner, f"background-color: {pal.err_bg}; border-bottom: 1px solid {pal.err_border};"),
                (self.error_label, f"color: {pal.err_fg}; font-weight: 500; background: transparent;"),
                (
                    self.header_card,
                    f"QFrame#EmailHeaderCard {{ background-color: {pal.header_bg}; color: {pal.title_fg}; "
                    f"border-bottom: 1px solid {pal.header_border}; padding: 4px; }}",
                ),
                (self.subject_label, f"color: {pal.title_fg}; background: transparent;"),
                (self.from_label, label_qss.format(size=font_px("footnote"), color=pal.body_fg)),
                (self.to_label, label_qss.format(size=font_px("footnote"), color=pal.secondary_fg)),
                (self.cc_label, label_qss.format(size=font_px("footnote"), color=pal.secondary_fg)),
                (self.reply_to_label, label_qss.format(size=font_px("footnote"), color=pal.secondary_fg)),
                (self.date_label, label_qss.format(size=font_px("caption"), color=pal.secondary_fg)),
                (
                    self.attach_frame,
                    f"QFrame#EmailAttachFrame {{ background-color: {pal.card_bg}; color: {pal.body_fg}; "
                    f"border-bottom: 1px solid {pal.header_border}; padding: 4px; }}",
                ),
                (
                    self.af_title,
                    f"font-size: {font_px('footnote')}px; font-weight: 600; color: {pal.link_fg}; background: transparent;",
                ),
                (
                    self.attach_list,
                    f"QListWidget {{ background: transparent; border: none; color: {pal.body_fg}; }} "
                    f"QListWidget::item {{ background: {pal.btn_bg}; color: {pal.body_fg}; border: 1px solid {pal.btn_border}; "
                    "border-radius: 4px; padding: 2px 8px; margin-right: 6px; } "
                    f"QListWidget::item:hover {{ background: {pal.btn_hover}; color: {pal.body_fg}; border-color: {accent}; }} "
                    f"QListWidget::item:selected {{ background: {accent}; color: {on_accent}; border-color: {accent}; }}",
                ),
                (self.browser, browser_qss),
            ]

            self._chip_styles = (chip_base, chip_selected, chip_btn_qss)
            for btn in (
                self.btn_mode_html,
                self.btn_mode_text,
                self.btn_mode_raw,
                self.btn_light_paper,
                self.btn_export_pdf,
                self.btn_preview_attach,
                self.btn_save_attach,
                self.btn_save_all_attach,
            ):
                styles.append((btn, mode_btn_qss))
            for badge, check in zip(self._check_badges, self._sender_checks.checks, strict=True):
                background, foreground = (
                    (pal.success_fg, pal.card_bg) if check.passed
                    else (pal.err_bg, pal.err_fg) if check.failed
                    else (pal.btn_bg, pal.secondary_fg)
                )
                styles.append((badge, (
                    f"background: {background}; color: {foreground}; border-radius: 4px; padding: 1px 6px; "
                    f"font-size: {font_px('caption')}px; font-weight: 600;"
                )))

            for widget, style in styles:
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)

            self._refresh_chip_styles()

            prev_dark = getattr(self, "_rendered_dark", None)
            prev_paper = getattr(self, "_rendered_light_paper", None)
            if (
                (prev_dark != dark or prev_paper != self._light_paper)
                and self._is_loaded
                and self._view_mode != "raw"
                and (
                    self._body_fragment is not None
                    or self._plain_body is not None
                    or (self._error_state is None and self.filepath)
                )
            ):
                self._render_body_html()
        finally:
            self._updating_theme = False

    def _refresh_chip_styles(self) -> None:
        chip_base, chip_selected, chip_btn_qss = getattr(self, "_chip_styles", ("", "", ""))
        for idx, chip in enumerate(self._attach_chips):
            target_qss = chip_selected if idx == self._selected_attachment_idx else chip_base
            if chip.styleSheet() != target_qss:
                chip.setStyleSheet(target_qss)
            if idx < len(self._attach_chip_buttons):
                for btn in self._attach_chip_buttons[idx]:
                    if btn.styleSheet() != chip_btn_qss:
                        btn.setStyleSheet(chip_btn_qss)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def _active_search_target(self) -> QWidget:
        return self.raw_viewer if self._view_mode == "raw" else self.browser

    def _connect_signals(self) -> None:
        self.btn_mode_html.clicked.connect(lambda: self.set_view_mode("html"))
        self.btn_mode_text.clicked.connect(lambda: self.set_view_mode("plain"))
        self.btn_mode_raw.clicked.connect(lambda: self.set_view_mode("raw"))
        self.btn_light_paper.toggled.connect(self.set_light_paper_background)
        self.btn_export_pdf.clicked.connect(self.export_pdf_dialog)

        self.btn_preview_attach.clicked.connect(self._preview_selected_attachment)
        self.btn_save_attach.clicked.connect(self._save_selected_attachment)
        self.btn_save_all_attach.clicked.connect(self._save_all_attachments)
        self.attach_list.itemDoubleClicked.connect(lambda _: self._save_selected_attachment())

        self._doc_search = DocumentSearch(self.search_bar, self._active_search_target)
        self.search_bar.closed.connect(self._on_search_closed)

        find_sc = QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        find_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def set_view_mode(self, mode: str) -> None:
        """Switch between ``html``, ``plain``, and ``raw`` display modes."""
        if mode not in ("html", "plain", "raw"):
            return
        self._view_mode = mode
        for btn, target in (
            (self.btn_mode_html, "html"),
            (self.btn_mode_text, "plain"),
            (self.btn_mode_raw, "raw"),
        ):
            btn.blockSignals(True)
            btn.setChecked(mode == target)
            btn.blockSignals(False)

        self.btn_light_paper.setEnabled(mode == "html")
        if hasattr(self, "_doc_search"):
            self._doc_search.clear()
        if mode == "raw":
            self.raw_viewer.setPlainText(self._raw_source)
            self.content_stack.setCurrentWidget(self.raw_viewer)
        else:
            self.content_stack.setCurrentWidget(self.browser)
            self._apply_theme()
            self._render_body_html()
        if hasattr(self, "_doc_search") and self.search_bar.isVisible() and self.search_bar.search_text:
            self._doc_search.refresh()

    def set_light_paper_background(self, enabled: bool) -> None:
        """Toggle crisp white paper background for HTML emails in dark mode."""
        self._light_paper = bool(enabled)
        self.btn_light_paper.blockSignals(True)
        self.btn_light_paper.setChecked(self._light_paper)
        self.btn_light_paper.blockSignals(False)
        self._apply_theme()
        if self._view_mode == "html" and self._is_loaded:
            self._render_body_html()

    def show_search_bar(self) -> None:
        self.search_bar.show_and_focus()

    def _on_search_closed(self) -> None:
        self.search_bar.hide()
        self._active_search_target().setFocus()

    def _find_text(self, text: str, forward: bool = True) -> None:
        """Search *text* in the rendered content (counted, highlighted, wrapping)."""
        self._doc_search.search(text, forward)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _render_body_html(self) -> None:
        """Render stored body fragment with theme-adapted CSS and inline CID resources."""
        dark = _panel_is_dark()
        use_light_paper = self._light_paper and self._view_mode == "html"
        self._rendered_dark = dark
        self._rendered_light_paper = self._light_paper
        css = _build_email_css(dark, light_paper=use_light_paper)

        for cid_url, img in self._inline_images:
            self.browser.document().addResource(
                QTextDocument.ResourceType.ImageResource,
                QUrl(cid_url),
                img,
            )

        full_html = f"<html><head>{css}</head><body>{self._body_html()}</body></html>"
        set_html_in_place(self.browser, self.zoomed(full_html))

    def _body_html(self) -> str:
        """The message text as HTML, as chosen by the view mode."""
        if self._view_mode == "plain":
            text = self._plain_body
            if text is None and self._body_fragment:
                text = html_to_plain_fallback(self._body_fragment)
            if text:
                escaped_text = html.escape(text)
                body_inner = f"<pre>{escaped_text}</pre>"
            else:
                body_inner = f"<i>{tr('(No plain text content)')}</i>"
        else:
            if self._body_fragment is not None:
                body_inner = self._body_fragment
            elif self._plain_body is not None:
                escaped_text = html.escape(self._plain_body).replace("\n", "<br/>")
                body_inner = f"<p>{escaped_text}</p>"
            else:
                body_inner = f"<i>{tr('(No content)')}</i>"
        return body_inner

    def _apply_header_labels(self) -> None:
        """Populate header labels using current language translations."""
        if self._raw_subject is None and self._raw_from is None:
            self.subject_label.setText(tr("No Subject"))
            self.from_label.setText("")
            self.to_label.setText("")
            self.cc_label.setText("")
            self.cc_label.hide()
            self.reply_to_label.setText("")
            self.reply_to_label.hide()
            self.date_label.setText("")
            return

        subject = self._raw_subject or tr("(No Subject)")
        from_hdr = self._raw_from or tr("Unknown Sender")
        to_hdr = self._raw_to or ""
        self.subject_label.setText(subject)
        self.from_label.setText(f"<b>{tr('From:')}</b> {html.escape(from_hdr)}")
        self.to_label.setText(f"<b>{ptr('email_header', 'To:')}</b> {html.escape(to_hdr)}" if to_hdr else "")
        if self._raw_cc:
            self.cc_label.setText(f"<b>{tr('Cc:')}</b> {html.escape(self._raw_cc)}")
            self.cc_label.show()
        else:
            self.cc_label.setText("")
            self.cc_label.hide()
        if self._raw_reply_to:
            self.reply_to_label.setText(f"<b>{tr('Reply-To:')}</b> {html.escape(self._raw_reply_to)}")
            self.reply_to_label.show()
        else:
            self.reply_to_label.setText("")
            self.reply_to_label.hide()
        self.date_label.setText(self._raw_date)

    def _show_sender_checks(self, checks: SenderChecks) -> None:
        """One badge for each check that the receiving server made."""
        self._sender_checks = checks
        for badge in self._check_badges:
            self._checks_layout.removeWidget(badge)
            badge.deleteLater()
        self._check_badges = []
        for position, check in enumerate(checks.checks):
            mark = "✓" if check.passed else "✕" if check.failed else "–"
            badge = QLabel(f"{mark} {check.method.upper()}: {check.result}", self._checks_row)
            badge.setTextFormat(Qt.TextFormat.PlainText)
            self._checks_layout.insertWidget(position, badge)
            self._check_badges.append(badge)
        self._label_sender_checks()
        self._checks_row.setVisible(bool(self._check_badges))

    def _label_sender_checks(self) -> None:
        for badge, check in zip(self._check_badges, self._sender_checks.checks, strict=True):
            lines = [check.detail]
            if self._sender_checks.server:
                lines.append(safe_tr("Reported by %s", self._sender_checks.server))
            badge.setToolTip("<p>" + "<br/>".join(
                html.escape(line) for line in "\n".join(lines).split("\n")) + "</p>")

    def _clear_attachment_chips(self) -> None:
        while self.attach_flow_layout.count():
            item = self.attach_flow_layout.takeAt(0)
            if item is not None:
                wid = item.widget()
                if wid is not None:
                    wid.setParent(None)
                    wid.deleteLater()
        self._attach_chips.clear()
        self._attach_chip_buttons.clear()
        self.attach_list.clear()
        self._selected_attachment_idx = -1

    def _select_attachment(self, idx: int) -> None:
        if 0 <= idx < len(self._attachments):
            self._selected_attachment_idx = idx
            self.attach_list.setCurrentRow(idx)
            self._refresh_chip_styles()

    def _rebuild_attachment_chips(self) -> None:
        self._clear_attachment_chips()
        if not self._attachments:
            self.attach_frame.hide()
            return

        for idx, att in enumerate(self._attachments):
            item_text = f"{att.filename} ({_format_size(att.estimated_size)})"
            self.attach_list.addItem(QListWidgetItem(item_text))

            chip = QFrame(self.attach_chips_container)
            chip.setObjectName("EmailAttachChip")
            c_layout = QHBoxLayout(chip)
            c_layout.setContentsMargins(6, 2, 4, 2)
            c_layout.setSpacing(4)

            name_btn = QPushButton(item_text, chip)
            name_btn.setFlat(True)
            name_btn.setToolTip(f"{att.filename} ({att.content_type}, {_format_size(att.estimated_size)})")
            name_btn.clicked.connect(lambda _checked=False, i=idx: self._select_attachment(i))
            c_layout.addWidget(name_btn)

            prev_btn = QPushButton(tr("Preview"), chip)
            prev_btn.setFlat(True)
            prev_btn.setToolTip(safe_tr("Preview attachment '%s'", att.filename))
            prev_btn.clicked.connect(lambda _checked=False, i=idx: self.preview_attachment(i))
            c_layout.addWidget(prev_btn)

            save_btn = QPushButton(tr("Save"), chip)
            save_btn.setFlat(True)
            save_btn.setToolTip(safe_tr("Save attachment '%s'", att.filename))
            save_btn.clicked.connect(lambda _checked=False, i=idx: self._save_attachment_at(i))
            c_layout.addWidget(save_btn)

            self.attach_flow_layout.addWidget(chip)
            self._attach_chips.append(chip)
            self._attach_chip_buttons.append((name_btn, prev_btn, save_btn))

        self._selected_attachment_idx = 0
        self.attach_list.setCurrentRow(0)
        self._refresh_chip_styles()
        self.attach_frame.show()

    def _cancel_active_parse(self) -> None:
        if self._active_runnable is not None:
            self._active_runnable.cancel()
            self._active_runnable = None

    def load(
        self, filepath: str, *, async_load: Optional[bool] = None, span: Optional[MessageSpan] = None
    ) -> None:
        """Show the message in *filepath*, or the one at *span* of a mailbox."""
        self._load_generation += 1
        current_gen = self._load_generation
        self._cancel_active_parse()
        self._cleanup_preview_resources()

        self.filepath = filepath
        self._span = span
        self._is_loaded = True
        self._error_state = None
        self._body_fragment = None
        self._plain_body = None
        self._raw_source = ""
        self._inline_images.clear()
        self._raw_subject = None
        self._raw_from = None
        self._raw_to = None
        self._raw_cc = ""
        self._raw_reply_to = ""
        self._raw_date = ""
        self._show_sender_checks(SenderChecks())
        self.btn_export_pdf.setEnabled(False)
        self.error_banner.hide()
        self._clear_attachment_chips()
        self._attachments.clear()
        self.attach_frame.hide()
        self.browser.clear()
        self.raw_viewer.clear()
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

        size = span.length if span is not None else st.st_size
        if size > self.MAX_RENDER_SIZE:
            size_detail = f"{_format_size(size)} > {_format_size(self.MAX_RENDER_SIZE)}"
            self._error_state = ("too_large", size_detail)
            self._show_error(safe_tr("Email file is too large to render (%s).", size_detail))
            return

        use_async = (
            async_load if async_load is not None
            else size >= self.async_parse_threshold or filepath.lower().endswith(".msg")
        )
        if use_async:
            self.subject_label.setText(tr("Loading email…"))
            runnable = EmailParseRunnable(current_gen, filepath, span)
            self._active_runnable = runnable
            self._pending_signals[current_gen] = runnable.signals
            runnable.signals.finished.connect(self._on_async_parsed, Qt.ConnectionType.QueuedConnection)
            runnable.signals.failed.connect(self._on_async_failed, Qt.ConnectionType.QueuedConnection)
            QThreadPool.globalInstance().start(runnable)
            return

        try:
            parsed = parse_email_file(filepath, span)
            self._apply_parsed_email(parsed)
        except Exception as e:
            _log.warning("Failed to parse email %s: %s", filepath, e)
            self._error_state = ("read_error", str(e))
            self._show_error(safe_tr("Could not read email file: %s", str(e)))

    def _on_async_parsed(self, generation: int, parsed: object) -> None:
        self._pending_signals.pop(generation, None)
        if generation != self._load_generation:
            return
        self._active_runnable = None
        if isinstance(parsed, ParsedEmail):
            self._apply_parsed_email(parsed)

    def _on_async_failed(self, generation: int, kind: str, detail: str) -> None:
        self._pending_signals.pop(generation, None)
        if generation != self._load_generation:
            return
        self._active_runnable = None
        self._error_state = (kind, detail)
        self._show_error(safe_tr("Could not read email file: %s", detail))

    def _apply_parsed_email(self, parsed: ParsedEmail) -> None:
        self._raw_subject = parsed.subject
        self._raw_from = parsed.sender
        self._raw_to = parsed.to
        self._raw_cc = parsed.cc
        self._raw_reply_to = parsed.reply_to
        self._raw_date = parsed.date
        self._apply_header_labels()
        self._show_sender_checks(parsed.sender_checks)
        self.btn_export_pdf.setEnabled(True)

        self._inline_images.clear()
        for cid_url, img_bytes in parsed.inline_images:
            img = QImage.fromData(img_bytes)
            if not img.isNull():
                self._inline_images.append((cid_url, img))

        self._body_fragment = parsed.html_body
        self._plain_body = parsed.plain_body
        self._raw_source = parsed.raw_source
        self._attachments = list(parsed.attachments)
        self._rebuild_attachment_chips()

        default_mode = "html" if self._body_fragment is not None else "plain"
        self.set_view_mode(default_mode)

    # -- PDF ---------------------------------------------------------------

    def _header_fields(self) -> list[tuple[str, str]]:
        return [
            (tr("From:"), self._raw_from or ""),
            (ptr("email_header", "To:"), self._raw_to or ""),
            (tr("Cc:"), self._raw_cc),
            (tr("Reply-To:"), self._raw_reply_to),
            ("", self._raw_date),
            (tr("📎 Attachments:"), ", ".join(item.filename for item in self._attachments)),
        ]

    def _printable_document(self) -> QTextDocument:
        """The message with its header, in light colours whatever the view shows."""
        rows = "".join(
            f"<tr><td><b>{html.escape(name)}</b></td><td>{html.escape(value)}</td></tr>"
            for name, value in self._header_fields() if value)
        header = (
            f"<h2>{html.escape(self._raw_subject or tr('(No Subject)'))}</h2>"
            f'<table cellpadding="2">{rows}</table><hr/>')
        document = QTextDocument()
        document.setDefaultFont(self.browser.document().defaultFont())
        for cid_url, image in self._inline_images:
            document.addResource(QTextDocument.ResourceType.ImageResource, QUrl(cid_url), image)
        css = _build_email_css(False)
        document.setHtml(f"<html><head>{css}</head><body>{header}{self._body_html()}</body></html>")
        return document

    def export_pdf(self, output_path: str) -> bool:
        """Write the message with its header to *output_path*."""
        if not self._is_loaded or self._raw_subject is None:
            return False
        try:
            from PySide6.QtPrintSupport import QPrinter

            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(output_path)
            self._printable_document().print_(printer)
            return os.path.isfile(output_path) and os.path.getsize(output_path) > 0
        except (ImportError, OSError, RuntimeError) as exc:
            _log.warning("Failed to export an e-mail as PDF to %s: %s", output_path, exc)
            return False

    def export_pdf_dialog(self) -> None:
        stem = os.path.splitext(self.filepath)[0] if self.filepath else "message"
        target, _ = QFileDialog.getSaveFileName(
            self, tr("Export to PDF"), f"{stem}.pdf", tr("PDF Files (*.pdf);;All Files (*)"))
        if target and not self.export_pdf(target):
            QMessageBox.warning(
                self, tr("Export Failed"), safe_tr("Could not export PDF to '%s'.", target))

    def _current_attachment_index(self) -> int:
        if 0 <= self._selected_attachment_idx < len(self._attachments):
            return self._selected_attachment_idx
        row = self.attach_list.currentRow()
        if 0 <= row < len(self._attachments):
            return row
        return 0 if self._attachments else -1

    def _save_selected_attachment(self) -> None:
        idx = self._current_attachment_index()
        if idx >= 0:
            self._save_attachment_at(idx)

    def _save_attachment_at(self, idx: int) -> None:
        if not (0 <= idx < len(self._attachments)) or not self.filepath:
            return
        att = self._attachments[idx]
        safe_fn = _sanitize_attachment_filename(att.filename)
        dest, _ = QFileDialog.getSaveFileName(self, tr("Save Attachment"), safe_fn)
        if not dest:
            return
        try:
            data = extract_attachment_bytes(self.filepath, att.part_index, self._span)
            with open(dest, "wb") as out:
                out.write(data)
            notify_in_window(self, tr("Attachment saved successfully."))
        except Exception as e:
            QMessageBox.warning(self, tr("Error"), safe_tr("Failed to save attachment: %s", str(e)))

    def _save_all_attachments(self) -> list[str]:
        if not self._attachments or not self.filepath:
            return []
        dest_dir = QFileDialog.getExistingDirectory(self, tr("Save All Attachments"))
        if not dest_dir:
            return []
        try:
            written = extract_all_attachments(self.filepath, self._attachments, dest_dir, self._span)
            notify_in_window(self, safe_tr("Saved %d attachment(s) successfully.", len(written)))
            return written
        except Exception as e:
            QMessageBox.warning(self, tr("Error"), safe_tr("Failed to save attachments: %s", str(e)))
            return []

    def _preview_selected_attachment(self) -> Optional[str]:
        idx = self._current_attachment_index()
        if idx < 0:
            return None
        return self.preview_attachment(idx)

    def preview_attachment(self, idx: int, *, open_dialog: bool = True) -> Optional[str]:
        """Lazily extract a single attachment to a sanitized temp path and preview it."""
        if not (0 <= idx < len(self._attachments)) or not self.filepath:
            return None
        self._select_attachment(idx)
        att = self._attachments[idx]
        try:
            temp_dir, extracted_path = extract_attachment_to_temp(self.filepath, att, self._span)
        except Exception as exc:
            _log.warning("Failed to preview attachment %s: %s", att.filename, exc)
            self._show_error(safe_tr("Could not preview attachment: %s", str(exc)))
            return None

        self._preview_temp_dirs.append(temp_dir)
        if open_dialog:
            self._open_preview_dialog(extracted_path, temp_dir)
        self.preview_opened.emit(extracted_path)
        return extracted_path

    def _open_preview_dialog(self, extracted_path: str, temp_dir: str) -> None:
        from .dialog import UniversalViewerDialog

        dlg = UniversalViewerDialog(extracted_path, parent=self.window())
        self._preview_dialogs.append(dlg)

        def _on_preview_closed() -> None:
            if dlg in self._preview_dialogs:
                self._preview_dialogs.remove(dlg)
            self._remove_preview_temp_dir(temp_dir)

        dlg.closed.connect(_on_preview_closed, Qt.ConnectionType.SingleShotConnection)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _remove_preview_temp_dir(self, temp_dir: str) -> None:
        if temp_dir in self._preview_temp_dirs:
            self._preview_temp_dirs.remove(temp_dir)
        shutil.rmtree(temp_dir, ignore_errors=True)

    def _cleanup_preview_resources(self) -> None:
        for dlg in list(self._preview_dialogs):
            try:
                dlg.close()
            except RuntimeError:
                pass
        self._preview_dialogs.clear()
        for td in list(self._preview_temp_dirs):
            shutil.rmtree(td, ignore_errors=True)
        self._preview_temp_dirs.clear()

    def zoom_in(self) -> None:
        if self._view_mode == "raw":
            self.raw_viewer.zoom_in()
        else:
            super().zoom_in()

    def zoom_out(self) -> None:
        if self._view_mode == "raw":
            self.raw_viewer.zoom_out()
        else:
            super().zoom_out()

    def reset_zoom(self) -> None:
        if self._view_mode == "raw":
            self.raw_viewer.zoom_reset()
        else:
            super().reset_zoom()

    def render_zoomed(self) -> None:
        self._render_body_html()

    def cleanup(self) -> None:
        self._load_generation += 1
        self._cancel_active_parse()
        self._pending_signals.clear()
        self._cleanup_preview_resources()
        super().cleanup()
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.browser.clear()
        self.raw_viewer.clear()
        self._body_fragment = None
        self._plain_body = None
        self._raw_source = ""
        self._inline_images.clear()
        self._raw_subject = None
        self._raw_from = None
        self._raw_to = None
        self._raw_cc = ""
        self._raw_reply_to = ""
        self._raw_date = ""
        self._error_state = None
        self._apply_header_labels()
        self._show_sender_checks(SenderChecks())
        self.btn_export_pdf.setEnabled(False)
        self._clear_attachment_chips()
        self._attachments.clear()
        self.attach_frame.hide()

    def text_parts(self) -> Iterator[str]:
        yield self.browser.toPlainText()

    def summary_lines(self) -> list[str]:
        return [f"{label} {value}" for label, value in self._header_fields() if value]

    def retranslate_ui(self) -> None:
        self.btn_mode_html.setText(tr("HTML"))
        self.btn_mode_text.setText(tr("Plain Text"))
        self.btn_mode_raw.setText(tr("Raw Source"))
        self.btn_light_paper.setText(tr("Light Paper"))
        self.btn_light_paper.setToolTip(tr("Force a light paper background for HTML emails in dark mode"))
        self.btn_export_pdf.setText(tr("Export to PDF"))
        self._label_sender_checks()
        self.af_title.setText(tr("📎 Attachments:"))
        self.btn_preview_attach.setText(tr("Preview"))
        self.btn_save_attach.setText(tr("Save Attachment..."))
        self.btn_save_all_attach.setText(tr("Save All..."))
        for idx, (_name_btn, prev_btn, save_btn) in enumerate(self._attach_chip_buttons):
            prev_btn.setText(tr("Preview"))
            save_btn.setText(tr("Save"))
            if idx < len(self._attachments):
                fn = self._attachments[idx].filename
                prev_btn.setToolTip(safe_tr("Preview attachment '%s'", fn))
                save_btn.setToolTip(safe_tr("Save attachment '%s'", fn))
        self.search_bar.retranslate_ui()
        self._apply_header_labels()
        if self._error_state is not None:
            kind, detail = self._error_state
            if kind == "empty":
                self._show_error(tr("Email file is empty or missing."))
            elif kind == "special":
                self._show_error(safe_tr("Skipped special file '%s': not a regular file", detail))
            elif kind == "too_large":
                self._show_error(safe_tr("Email file is too large to render (%s).", detail))
            elif kind == "read_error":
                self._show_error(safe_tr("Could not read email file: %s", detail))
        elif self._is_loaded and self._view_mode != "raw" and self._body_fragment is None and self.filepath:
            self._render_body_html()
