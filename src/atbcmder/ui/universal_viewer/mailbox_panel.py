"""MailboxPanel — the messages of an mbox file, with the selected one below."""
from __future__ import annotations

from typing import Iterator, Optional

from PySide6.QtCore import QDateTime, QLocale, Qt, QTimer
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr

from .base_panel import ViewerCapabilities
from .email_panel import EmailPanel
from .mail_source import MailboxEntry, index_mailbox
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, ViewerFileError
from .viewer_palette import ViewerPalette


def _date_text(timestamp: object) -> str:
    if not isinstance(timestamp, float):
        return ""
    return QLocale().toString(QDateTime.fromSecsSinceEpoch(int(timestamp)), QLocale.FormatType.ShortFormat)


_COLUMNS = (
    Column(lambda: tr("From"), width=220),
    Column(lambda: tr("Subject"), stretch=True),
    Column(lambda: tr("Date"), text=_date_text, width=150),
)


class MailboxPanel(StructuredPanel):
    """Indexes the mailbox by position and reads one message at a time."""

    SUPPORTED_EXTENSIONS = frozenset({".mbox"})
    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.messages = RecordTable(_COLUMNS, self.splitter)
        self.email = EmailPanel(self.splitter)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([240, 360])
        layout.addWidget(self.splitter)
        # Holding an arrow key must not parse every message on the way.
        self._pick_timer = QTimer(self)
        self._pick_timer.setSingleShot(True)
        self._pick_timer.setInterval(80)
        self._pick_timer.timeout.connect(self._open_picked)
        self._picked = self._opened = -1
        self.messages.current_changed.connect(self._on_current)
        self.filter_edit = self.messages.filter_edit

    def read_file(self, ctx: JobContext, filepath: str) -> list[MailboxEntry]:
        entries = index_mailbox(filepath, ctx.check, ctx.publish)
        if not entries:
            raise ViewerFileError(tr("This mailbox contains no messages."))
        return entries

    def show_result(self, result: list[MailboxEntry]) -> None:
        opened = self._opened
        self.messages.set_rows([(e.sender, e.subject, e.timestamp) for e in result])
        self.messages.select_source_row(max(0, self._picked))
        self._pick_timer.stop()
        if self._picked != opened:  # the message may be open already from the first part of the list
            self._open_picked()

    def _on_current(self, row: int) -> None:
        self._picked = row
        self._pick_timer.start()

    def _open_picked(self) -> None:
        if self._result and 0 <= self._picked < len(self._result):
            self._opened = self._picked
            self.email.load(self.filepath, span=self._result[self._picked].span)

    def clear_content(self) -> None:
        self._pick_timer.stop()
        self._picked = self._opened = -1
        self.messages.set_rows([])
        self.email.cleanup()

    @property
    def is_loading(self) -> bool:
        return super().is_loading or self._pick_timer.isActive() or self.email.is_loading

    def prepare_reuse(self) -> None:
        super().prepare_reuse()
        self.email.prepare_reuse()

    def get_search_widget(self) -> Optional[QWidget]:
        return self.email.get_search_widget()

    def show_search_bar(self) -> None:
        self.email.show_search_bar()

    def zoom_in(self) -> None:
        self.email.zoom_in()

    def zoom_out(self) -> None:
        self.email.zoom_out()

    def reset_zoom(self) -> None:
        self.email.reset_zoom()

    def focus_content(self) -> None:
        self.messages.view.setFocus()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.messages.apply_theme()

    def text_parts(self) -> Iterator[str]:
        return self.email.text_parts()

    def summary_lines(self) -> list[str]:
        return self.email.summary_lines()

    def retranslate_ui(self) -> None:
        self.messages.retranslate_ui()
        self.email.retranslate_ui()
        super().retranslate_ui()
