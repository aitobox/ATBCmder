"""OfficeViewerPanel — read-only F3 view of Office files, drawn by the ATBOffice engine."""
from __future__ import annotations

from typing import cast

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from atbcmder.core import office_bridge
from atbcmder.core.i18n import tr
from atbcmder.core.office_bridge import OfficeEmbedProtocol
from atbcmder.core.theme_metrics import insets, space

from .base_panel import BaseViewerPanel, ViewerCapabilities
from .office_support import HostContextMenu, PasswordPrompt, copy_from, localized_place
from .search_bar import ViewerSearchBar


class OfficeViewerPanel(BaseViewerPanel):
    """Shows word-processing documents, workbooks and presentations as they print."""

    SUPPORTED_EXTENSIONS = frozenset({
        ".docx", ".docm", ".dotx", ".dotm", ".doc", ".rtf",
        ".xlsx", ".xlsm", ".xltx", ".xltm", ".xls", ".xlt",
        ".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm",
    })
    REQUIRED_PACKAGES = ["atboffice"]
    CAPABILITIES = (
        ViewerCapabilities.SEARCH
        | ViewerCapabilities.ZOOM
        | ViewerCapabilities.EDIT_HANDOFF
        | ViewerCapabilities.NATIVE_TOOLBAR
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath = ""
        self.embed: OfficeEmbedProtocol | None = None
        self._prompt = PasswordPrompt(self)
        self._locked = False
        self._too_large = False
        self._place = ""
        self._zoom = 1.0
        self._chosen_zoom: float | None = None  # set by the user, kept across files

        self._zoom_out_action = QAction(self)
        self._zoom_out_action.triggered.connect(self.zoom_out)
        self._zoom_reset_action = QAction(self)
        self._zoom_reset_action.triggered.connect(self.reset_zoom)
        self._zoom_in_action = QAction(self)
        self._zoom_in_action.triggered.connect(self.zoom_in)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        #: Holds the bar that points to the full ATBOffice.
        self.notice_slot = QVBoxLayout()
        layout.addLayout(self.notice_slot)

        self.stack = QStackedWidget(self)
        self.placeholder = self._build_placeholder()
        self.stack.addWidget(self.placeholder)
        layout.addWidget(self.stack, 1)

        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self.search_bar.search_text_changed.connect(self._on_search_text_changed)
        self.search_bar.find_next_requested.connect(lambda: self._find(True))
        self.search_bar.find_prev_requested.connect(lambda: self._find(False))
        self.search_bar.closed.connect(self._clear_find)
        layout.addWidget(self.search_bar)
        self._search_timer = QTimer(self)  # a search reads the whole document
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(lambda: self._find(True))

        self.place_label = QLabel(self)
        self.zoom_label = QLabel(self)
        status = QWidget(self)
        status_layout = QHBoxLayout(status)
        status_layout.setContentsMargins(*insets("sm", "xs"))
        status_layout.addWidget(self.place_label)
        status_layout.addStretch(1)
        status_layout.addWidget(self.zoom_label)
        layout.addWidget(status)

        self.bind_theme(self._refresh_icons)
        self._refresh_icons()
        self.retranslate_ui()

    def _build_placeholder(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("lg"))
        self.message_label = QLabel(page)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.retry_button = QPushButton(page)
        self.retry_button.clicked.connect(self._retry)
        layout.addStretch(1)
        layout.addWidget(self.message_label)
        layout.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load(self, filepath: str) -> None:
        """Show *filepath*; problems are explained in place of the document."""
        self._release_embed()
        self.filepath = filepath
        self._is_loaded = False
        self._locked = False
        self._place = ""
        self._zoom = 1.0
        self._too_large = office_bridge.exceeds_render_limit(filepath)
        self._update_status()
        if self._too_large:
            self._show_message(tr("This file is too large to preview."))
            return

        embed = office_bridge.create_office_widget(filepath, read_only=True, parent=self)
        self.embed = embed
        embed.document_loaded.connect(self._on_document_loaded)
        embed.load_failed.connect(self._on_load_failed)
        embed.page_or_sheet_changed.connect(self._on_place_changed)
        embed.zoom_changed.connect(self._on_zoom_changed)
        widget = cast(QWidget, embed)
        HostContextMenu(widget, self._fill_context_menu)
        self.stack.addWidget(widget)
        self._open()

    def _open(self) -> None:
        """Read the file into the embedded view, asking for a password when it needs one."""
        if self.embed is None:
            return
        self._prompt = PasswordPrompt(self)
        self.embed.load_file(self.filepath, password_provider=self._prompt)

    def _retry(self) -> None:
        if self.embed is None:
            self.load(self.filepath)
        else:
            self._open()

    def _on_document_loaded(self, _info: dict) -> None:
        self._is_loaded = True
        self._locked = False
        self.stack.setCurrentWidget(cast(QWidget, self.embed))
        if self.embed is not None and self._chosen_zoom is not None:
            self.embed.set_zoom(self._chosen_zoom)

    def _on_load_failed(self, message: str) -> None:
        self._locked = self._prompt.asked
        self._show_message(message)

    def _show_message(self, message: str) -> None:
        self.message_label.setText(message)
        self.retry_button.setHidden(self._too_large)
        self._update_retry_text()
        self.stack.setCurrentWidget(self.placeholder)

    def _release_embed(self) -> None:
        embed, self.embed = self.embed, None
        self._search_timer.stop()
        if embed is None:
            return
        embed.cleanup()
        widget = cast(QWidget, embed)
        self.stack.removeWidget(widget)
        widget.hide()
        widget.deleteLater()

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def _on_search_text_changed(self, text: str) -> None:
        if text:
            self._search_timer.start()
        else:
            self._clear_find()

    def _find(self, forward: bool) -> None:
        self._search_timer.stop()
        query = self.search_bar.search_text
        if self.embed is None or not self._is_loaded or not query:
            return
        index, total = self.embed.find(query, forward=forward, case_sensitive=self.search_bar.case_sensitive)
        self.search_bar.set_match_info(index + 1, total)

    def _clear_find(self) -> None:
        self._search_timer.stop()
        if self.embed is not None:
            self.embed.clear_find()
        self.search_bar.set_match_info(0, 0)

    def find_next(self) -> None:
        self._find(True)

    def find_prev(self) -> None:
        self._find(False)

    def clear_search(self) -> None:
        """Empty the search field and forget the current match."""
        self.search_bar.clear_search()

    # ------------------------------------------------------------------
    # Zoom, copy, chrome
    # ------------------------------------------------------------------

    def zoom_in(self) -> None:
        if self.embed is not None:
            self.embed.zoom_in()
            self._chosen_zoom = self._zoom

    def zoom_out(self) -> None:
        if self.embed is not None:
            self.embed.zoom_out()
            self._chosen_zoom = self._zoom

    def reset_zoom(self) -> None:
        self._chosen_zoom = None
        if self.embed is not None:
            self.embed.reset_zoom()

    def view_state(self) -> object:
        return self._chosen_zoom

    def restore_view_state(self, state: object) -> None:
        if isinstance(state, float):
            self._chosen_zoom = state

    def copy(self) -> None:
        """Copy the selection to the clipboard."""
        if self.embed is not None and self._is_loaded:
            copy_from(self.embed)

    def _fill_context_menu(self, menu: QMenu) -> None:
        menu.addAction(tr("Copy"), self.copy)

    def _on_place_changed(self, place: str) -> None:
        self._place = place
        self._update_status()

    def _on_zoom_changed(self, factor: float) -> None:
        self._zoom = factor
        self._update_status()

    def _update_status(self) -> None:
        self.place_label.setText(localized_place(self._place))
        percent = f"{round(self._zoom * 100)}%"
        self.zoom_label.setText(percent)
        self._zoom_reset_action.setText(percent)

    def get_toolbar_actions(self) -> list[QAction]:
        return [self._zoom_out_action, self._zoom_reset_action, self._zoom_in_action]

    def focus_content(self) -> None:
        if self.embed is not None and self._is_loaded:
            cast(QWidget, self.embed).setFocus()
        elif not self.retry_button.isHidden():
            self.retry_button.setFocus()

    def _refresh_icons(self, *_args: object) -> None:
        from ..utils import lucide_icon
        for action, name in ((self._zoom_out_action, "viewer-zoom-out"), (self._zoom_in_action, "viewer-zoom-in")):
            icon = lucide_icon(name, 20)
            if icon is not None:
                action.setIcon(icon)

    def _update_retry_text(self) -> None:
        self.retry_button.setText(tr("Unlock…") if self._locked else tr("Retry"))

    def retranslate_ui(self) -> None:
        self._zoom_out_action.setText(tr("Zoom Out"))
        self._zoom_in_action.setText(tr("Zoom In"))
        self._zoom_reset_action.setToolTip(tr("Actual Size"))
        if self._too_large:
            self.message_label.setText(tr("This file is too large to preview."))
        self._update_retry_text()
        self.search_bar.retranslate_ui()
        self._update_status()

    def cleanup(self) -> None:
        """Release the document before the viewer drops the panel."""
        self._release_embed()
        super().cleanup()
