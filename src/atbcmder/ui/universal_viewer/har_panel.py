"""HarPanel — requests of an HTTP archive as a table with a waterfall and a detail view."""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QSplitter,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import tr

from . import har_reader
from .base_panel import ViewerCapabilities
from .code_pane import CodePane
from .fact_card import CardArea, Fact
from .har_reader import HarEntry, read_har
from .panel_job import JobContext
from .record_table import Column, RecordTable
from .structured_panel import StructuredPanel, ViewerFileError, format_size
from .viewer_palette import ViewerPalette, viewer_palette

_DURATION, _WATERFALL = 7, 8


def _status_color(value: object) -> Optional[str]:
    if not isinstance(value, int) or value < 200:
        return "secondary_fg"  # 0 means the request was blocked or never finished
    if value < 300:
        return "success_fg"
    if value < 400:
        return "link_fg"
    return "warn_fg" if value < 500 else "err_fg"


def format_ms(value: object) -> str:
    """``1234.5`` -> ``1.23 s``."""
    if not isinstance(value, (int, float)):
        return ""
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"


def _syntax_for(mime: str) -> str:
    for token, extension in (("json", ".json"), ("html", ".html"), ("javascript", ".js"), ("css", ".css"),
                             ("xml", ".xml")):
        if token in mime:
            return extension
    return ""


class WaterfallDelegate(QStyledItemDelegate):
    """Draws when a request ran on the time axis of the whole recording."""

    def __init__(self, table: RecordTable) -> None:
        super().__init__(table)
        self._table = table
        self.total = 1.0

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> None:
        super().paint(painter, option, index)
        values = self._table.model.row_values(index.row())
        rect = QRectF(option.rect).adjusted(6, 0, -6, 0)  # type: ignore[attr-defined]
        left = rect.left() + rect.width() * values[_WATERFALL] / self.total
        width = max(2.0, rect.width() * values[_DURATION] / self.total)
        height = min(8.0, rect.height() - 4)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(getattr(viewer_palette(), _status_color(values[2]) or "link_fg")))
        painter.drawRoundedRect(QRectF(left, rect.center().y() - height / 2, width, height), 2, 2)
        painter.restore()


class HarPanel(StructuredPanel):
    """Sortable, filterable request list; the selected request is explained below it."""

    SUPPORTED_EXTENSIONS = frozenset({".har"})
    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.HAR]
    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.EDIT_HANDOFF

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.table = RecordTable([
            Column(lambda: "#", numeric=True),
            Column(lambda: tr("Method")),
            Column(lambda: tr("Status"), text=lambda value: str(value) if value else "—", color=_status_color),
            Column(lambda: tr("Host")),
            Column(lambda: tr("Path"), stretch=True),
            Column(lambda: tr("Type")),
            Column(lambda: tr("Size"), text=lambda value: format_size(value or 0), numeric=True),
            Column(lambda: tr("Duration"), text=format_ms, numeric=True),
            Column(lambda: tr("Waterfall"), text=lambda _value: "", width=180),
        ], self.splitter)
        self.filter_edit = self.table.filter_edit
        self.waterfall = WaterfallDelegate(self.table)
        self.table.view.setItemDelegateForColumn(_WATERFALL, self.waterfall)
        self.table.current_changed.connect(self._show_entry)

        self.tabs = QTabWidget(self.splitter)
        self.tabs.setDocumentMode(True)
        self.overview = CardArea(3, self.tabs)
        self.headers_page = CardArea(2, self.tabs)
        self.cookies_page = CardArea(2, self.tabs)
        self.request_body = CodePane(self.tabs)
        self.response_body = CodePane(self.tabs)
        for page in (self.overview, self.headers_page, self.cookies_page, self.request_body, self.response_body):
            self.tabs.addTab(page, "")
        self.tabs.currentChanged.connect(lambda _index: self._load_body())
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        layout.addWidget(self.splitter)
        self._body_for: dict[CodePane, int] = {}

    # -- loading -----------------------------------------------------------

    def read_file(self, ctx: JobContext, filepath: str) -> list[HarEntry]:
        if os.path.getsize(filepath) > self.MAX_RENDER_SIZE:
            raise ViewerFileError(tr("File too large"))
        with open(filepath, "rb") as handle:
            data = handle.read(self.MAX_RENDER_SIZE)
        ctx.check()
        return read_har(data.removeprefix(b"\xef\xbb\xbf"), ctx)

    def show_result(self, result: list[HarEntry]) -> None:
        self.waterfall.total = max((entry.start + entry.duration for entry in result), default=0.0) or 1.0
        self.table.set_rows([
            (number, entry.method, entry.status, entry.host, entry.path, entry.mime, entry.size,
             entry.duration, entry.start)
            for number, entry in enumerate(result, 1)
        ])
        self.tabs.setVisible(bool(result))
        if result:
            self.table.view.selectRow(0)
            self._show_entry(self.table.model.source_row(0))

    def clear_content(self) -> None:
        self.table.set_rows([])
        self._clear_details()

    def _clear_details(self) -> None:
        self._body_for.clear()
        for area in (self.overview, self.headers_page, self.cookies_page):
            area.clear_cards()
        for pane in (self.request_body, self.response_body):
            pane.set_text("")

    # -- details -----------------------------------------------------------

    def _entry(self, position: int) -> Optional[HarEntry]:
        entries = self._result
        return entries[position] if entries and 0 <= position < len(entries) else None

    def _current_position(self) -> int:
        index = self.table.view.currentIndex()
        return self.table.model.source_row(index.row()) if index.isValid() else -1

    def _show_entry(self, position: int) -> None:
        entry = self._entry(position)
        if entry is None:
            return
        raw = entry.raw
        self.overview.set_card(0, "", [
            Fact("URL", entry.url, copyable=True),
            Fact(tr("Method"), entry.method),
            Fact(tr("Status"), f"{entry.status} {(raw.get('response') or {}).get('statusText', '')}".strip()),
            Fact(tr("Type"), entry.mime),
            Fact(tr("Size"), format_size(entry.size)),
            Fact(tr("Started"), str(raw.get("startedDateTime") or "")),
            Fact(tr("Duration"), format_ms(entry.duration)),
        ])
        self._fill(self.overview, 1, tr("Query"), har_reader.name_value_pairs(raw, "request", "queryString"))
        self._fill(self.overview, 2, tr("Timings"), [(name, format_ms(value)) for name, value in har_reader.timings(raw)])
        for area, key in ((self.headers_page, "headers"), (self.cookies_page, "cookies")):
            for number, (side, title) in enumerate((("request", tr("Request")), ("response", tr("Response")))):
                self._fill(area, number, title, har_reader.name_value_pairs(raw, side, key))
        self._body_for.clear()
        self._load_body()

    @staticmethod
    def _fill(area: CardArea, number: int, title: str, pairs: list[tuple[str, str]]) -> None:
        area.set_card(number, title, [Fact(name, value) for name, value in pairs[:500]])

    def _load_body(self) -> None:
        """Decode and format a body the first time its tab is opened for this request."""
        pane = self.tabs.currentWidget()
        if pane not in (self.request_body, self.response_body):
            return
        position = self._current_position()
        entry = self._entry(position)
        if entry is None or self._body_for.get(pane) == position:
            return
        self._body_for[pane] = position
        text, mime = har_reader.body(entry.raw, "request" if pane is self.request_body else "response")
        pane.set_text(text or tr("No text content."), _syntax_for(mime) if text else "")

    # -- appearance --------------------------------------------------------

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.table.apply_theme()
        for area in (self.overview, self.headers_page, self.cookies_page):
            area.apply_palette(pal)
        for pane in (self.request_body, self.response_body):
            pane.apply_palette(pal)

    def focus_content(self) -> None:
        self.table.view.setFocus()

    def retranslate_ui(self) -> None:
        titles = (tr("Details"), tr("Headers"), tr("Cookies"), tr("Request body"), tr("Response body"))
        for index, title in enumerate(titles):
            self.tabs.setTabText(index, title)
        self.table.retranslate_ui()
        for pane in (self.request_body, self.response_body):
            pane.retranslate_ui()
        super().retranslate_ui()
